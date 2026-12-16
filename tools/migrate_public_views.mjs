// Convert a reviewed public declarative package, preserving its existing UI
// projection and the shared rules helpers that projection calls.
import {readFileSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {isDeepStrictEqual} from 'node:util';
import {transformSync} from 'esbuild';

import {parse} from 'acorn';
import {IDENTITY_VIEW, PUBLIC_PROJECTION} from './public_view_format.mjs';

const nameOf = node => node?.name ?? node?.value;
const member = node => node?.type === 'MemberExpression' ? nameOf(node.property) : null;

function stripMethods(source, methods) {
  const edits = [];
  const remove = (node, next, previous) => edits.push(next
    ? [node.start, next.start]
    : [previous?.end ?? node.start, node.end]);
  function visit(node) {
    if (node.type === 'ObjectExpression' || node.type === 'ObjectPattern') {
      let previous, start;
      for (const property of node.properties) {
        if (methods.has(nameOf(property.key))) {
          start ??= property;
        } else {
          if (start) remove(start, property, previous);
          start = null;
          previous = property;
          visit(property);
        }
      }
      if (start) {
        const end = node.end - 1;
        edits.push([previous?.end ?? start.start, end]);
      }
      return;
    }
    if ((node.type === 'ExpressionStatement' && node.expression.type === 'AssignmentExpression' &&
        methods.has(member(node.expression.left))) ||
        (node.type === 'VariableDeclaration' &&
         node.declarations.every(declaration => methods.has(member(declaration.init))))) {
      remove(node);
      return;
    }
    for (const value of Object.values(node)) {
      if (Array.isArray(value)) value.forEach(item => { if (item?.type) visit(item); });
      else if (value?.type) visit(value);
    }
  }
  visit(parse(source, {ecmaVersion: 'latest'}));
  for (const [start, end] of edits.sort((a, b) => b[0] - a[0])) {
    source = source.slice(0, start) + source.slice(end);
  }
  return source;
}

const VIEW_ADAPTER = `
  gameUI.presentView = presentPublicState;
  const reduce = gameUI.reduce;
  const animations = gameUI.getLastMoveAnimations;
  let rawState, presentedState;
  if (animations) gameUI.getLastMoveAnimations = function (view, scene) {
    return animations.call(this, view === rawState ? presentedState : view, scene);
  };
  gameUI.reduce = function (input, local) {
    const message = input.type === 'ui_event' ? input.state_changed : input;
    const state = message?.view ?? message?.state;
    if (state == null) return reduce.call(this, input, local);
    const players = (message.players || []).map(player => ({
      id: player.player_id ?? player.id,
      display_name: player.name ?? player.display_name ?? '',
      picture_url: player.picture_url ?? '',
      kind: player.kind,
      active: player.active !== false,
    }));
    const viewer = players[message.my_player_index]?.id ?? null;
    const project = (position, moveCount) => position == null ? position :
      presentPublicState(position, viewer, {players, move_count: moveCount ?? 0, pot: message.token_pot ?? 0});
    const view = project(state, message.move_count);
    rawState = state;
    presentedState = view;
    const displayed = {...message, state: view, view};
    if (message.presentation_history) displayed.presentation_history = message.presentation_history.map(
      frame => ({...frame, view: project(frame.view, frame.move_count)}));
    if (input.type === 'ui_event') return reduce.call(this, {...input, state_changed: displayed}, local);
    return reduce.call(this, displayed, local);
  };
`;

export function migratePackage(pkg) {
  if (!pkg.all_state_public || pkg.server_code.endsWith(IDENTITY_VIEW)) return pkg;
  const tests = structuredClone(pkg.unit_tests);
  const server = stripMethods(pkg.server_code, new Set(['viewFor'])).trimEnd() + '\n' + IDENTITY_VIEW;
  let ui = pkg.declarative_ui;
  if (!/\bviewFor\s*\(\s*(\w+)\s*\)\s*\{\s*return\s+\1\s*;?\s*\}/.test(pkg.server_code)) {
    const clientRules = stripMethods(pkg.server_code, new Set([
        'newMatch', 'applyMove', 'playerJoined', 'playerLeft', 'computerMove', 'randomMove',
      ]));
    const projection = transformSync(`
      const presentPublicState = (() => {
        class InvalidMove extends Error {}
        ${clientRules}
        return (state, viewer, ctx) => game.viewFor(state, viewer, ctx);
      })();
      ${VIEW_ADAPTER}
    `, {treeShaking: true, minifyWhitespace: true, legalComments: 'none', target: 'es2020'}).code;
    ui = {...ui, ui_code: ui.ui_code + PUBLIC_PROJECTION + '{\n' + projection + '}\n'};
  }
  tests.view_schema = tests.state_schema;
  for (const test of tests.cases) {
    test.view_of_mover = test.view_of_other = test.state;
    if ('expected_state' in test) test.expected_view_of_mover = test.expected_view_of_other = test.expected_state;
  }
  const migrated = {...pkg, server_code: server, declarative_ui: ui, unit_tests: tests};
  if (ui !== pkg.declarative_ui) delete migrated.client_code;
  return migrated;
}

// Preserve formatting and key ordering outside replaced JSON values.
function updateDocument(source, before, after) {
  const {expression} = parse('(' + source + ')', {ecmaVersion: 'latest'}).body[0];
  const edits = [];
  function update(node, original, value) {
    if (isDeepStrictEqual(original, value)) return;
    if (node.type === 'ObjectExpression' && Object.keys(original).length === Object.keys(value).length &&
        Object.keys(original).every(key => Object.hasOwn(value, key))) {
      for (const {key, value: field} of node.properties) update(field, original[key.value], value[key.value]);
    } else if (node.type === 'ArrayExpression' && Array.isArray(value) && original.length === value.length) {
      node.elements.forEach((element, index) => update(element, original[index], value[index]));
    } else {
      const start = node.start - 1, end = node.end - 1;
      const indent = source.slice(source.lastIndexOf('\n', start) + 1, start).match(/^ */)[0];
      edits.push([start, end, JSON.stringify(value, null, 2).replaceAll('\n', '\n' + indent)]);
    }
  }
  update(expression, before, after);
  for (const [start, end, value] of edits.sort((a, b) => b[0] - a[0])) {
    source = source.slice(0, start) + value + source.slice(end);
  }
  return source;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  let failed = false;
  for (const path of process.argv.slice(2)) {
    try {
      const input = readFileSync(path, 'utf8');
      const pkg = JSON.parse(input);
      const migrated = migratePackage(pkg);
      if (migrated !== pkg) writeFileSync(path, updateDocument(input, pkg, migrated));
    } catch (error) {
      failed = true;
      console.error(path + ': ' + error.message);
    }
  }
  process.exitCode = Number(failed);
}
