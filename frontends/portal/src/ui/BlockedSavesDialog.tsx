import React, {useState} from 'react';
import {Platform} from 'react-native';
import {visibleErrorMessage} from '../core/account-scope';
import type {BlockedMatchSave} from '../core/types';
import {copyText} from '../platform/i18n';
import {Button, Card, Copy, Dialog, Notice, Row, Title} from './components';
import {useApp} from './context';
import {matchGameName} from './match-game';

export function BlockedSavesDialog({onClose}: {onClose: () => void}) {
  const {p, run, openMatch} = useApp();
  const [error, setError] = useState('');
  const retry = async (save: BlockedMatchSave) => {
    setError('');
    try {
      await p.actions.retryBlockedSave(save.id, save.reason);
    } catch (failure) {
      const message = visibleErrorMessage(failure);
      if (message) setError(message);
    }
  };
  const open = (id: string) => run(async () => {
    const board = await p.actions.blockedSaveBoard(id);
    if (!board) {
      setError(copyText('This saved match is no longer available for review.'));
      return;
    }
    onClose();
    await openMatch(id, board);
  });
  const exportSave = async (id: string) => {
    setError('');
    try {
      const snapshot = await p.actions.exportBlockedSave(id);
      if (!snapshot) throw new Error(copyText('This saved match is no longer available for review.'));
      const blob = new Blob([JSON.stringify(snapshot)], {type: 'application/json'});
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'buildplay-saved-match.json';
      document.body.appendChild(link);
      try {link.click();} finally {
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
      }
    } catch (failure) {
      const message = visibleErrorMessage(failure);
      if (message) setError(message);
    }
  };
  return <Dialog visible title={copyText('Review pending saves')} onClose={onClose}>
    {error && <Notice error>{error}</Notice>}
    {p.blockedMatchSaves.map(save => {
      const name = save.game && matchGameName(save.game, p, copyText('Tic-tac-toe'));
      const kind = save.kind === 'lobby' ? copyText('New multiplayer lobby')
        : save.kind === 'single_player' ? copyText('Single-player save')
        : save.count === 1 ? copyText('Multiplayer move') : copyText('{v0} multiplayer moves', {v0: save.count});
      return <Card key={save.id} testID={`blocked-save-${save.id}`}>
        <Title small>{name || copyText('Match {v0}', {v0: save.id.slice(-8)})}</Title>
        <Copy small muted>{kind}</Copy>
        <Copy>{save.unavailableGameVersion
          ? copyText('The cloud cannot use this match’s original game version. Your turns are still on this device. Retry if the original version becomes available again.')
          : save.reason}</Copy>
        <Row>
          {save.canOpen && <Button secondary compact onPress={() => open(save.id)}>{copyText('Open match')}</Button>}
          {!save.hasConflictWithServer && <Button secondary compact disabled={!p.network || p.syncingSaves}
            onPress={() => retry(save)}>{copyText('Retry save')}</Button>}
          {Platform.OS === 'web' && save.unavailableGameVersion && <Button secondary compact
            onPress={() => exportSave(save.id)}>{copyText('Export saved turns')}</Button>}
        </Row>
      </Card>;
    })}
    {p.blockedMatchSaves.length === 0 && <Notice role="status">{p.pending === 0
      ? copyText('All saves are synced.')
      : p.syncingSaves ? copyText('Syncing saved items…') : copyText('Remaining saves are queued for sync.')}</Notice>}
  </Dialog>;
}
