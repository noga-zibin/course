// Insert checkpoints in a CI-only copy of the existing acceptance journeys.
// Keep all original assertions, hooks and fixtures intact.
const fs=require('node:fs');
const {parse}=require('../../frontends/portal/node_modules/@babel/parser');
const traverse=require('../../frontends/portal/node_modules/@babel/traverse').default;
const root='frontends/portal/e2e';
for(const name of fs.readdirSync(root).filter(n=>n.endsWith('.spec.ts'))){
  const file=root+'/'+name;
  let text=fs.readFileSync(file,'utf8');
  const source=parse(text,{sourceType:'module',plugins:['typescript']});
  const inserts=[];
  traverse(source,{ExpressionStatement({node,parent}){
    if(parent.type==='BlockStatement'&&node.expression.type==='AwaitExpression'){
      const call=text.slice(node.start,node.end);
      const assertion=/^await\s+expect\s*\([\s\S]*\)\.(not\.)?to(Be(Visible|Enabled|Checked|Disabled|Focused|InViewport|Hidden)|Have(Text|Value|Count|JSProperty|AccessibleName)|ContainText)\(/;
      // Explicit screenshots can follow gestures or geometry assertions that
      // otherwise leave no checkpoint in the website gallery.
      const interaction=/\.(click|tap|fill|check|uncheck|press|selectOption|setInputFiles|goto|reload|goBack|hover|scrollIntoViewIfNeeded|setViewportSize|screenshot)\(/;
      // helpers.ts is outside the instrumented specs. Record helper captures
      // at the call site so the setup survives the next click and deduplication.
      const screenshot=/^await\s+(\w+)\.screenshot\(/.exec(call);
      const setup=/^await\s+capturePassAndPlaySetup\(\s*(\w+)\s*,/.exec(call);
      // A full-page shot attached to Playwright is also an explicit checkpoint.
      // Only pass a Page to visualCheckpoint, never a cropped locator attachment.
      const attachment=/^await\s+info\.attach\([\s\S]*?\bbody:\s*await\s+(page)\.screenshot\(/.exec(call);
      const screenshotPage=screenshot?.[1]??setup?.[1]??attachment?.[1];
      if(screenshotPage||assertion.test(call)||interaction.test(call)||/^await\s+showFully\(/.test(call)){
        const line=node.loc.start.line;
        inserts.push([node.end,';await visualCheckpoint('+line+(screenshotPage?','+screenshotPage:'')+');']);
      }
    }
  }});
  // AST visitation is pre-order. A handler can contain another awaited
  // interaction, so splice in descending source order, including nested calls.
  for(const [offset,code] of inserts.sort(([a],[b])=>b-a))text=text.slice(0,offset)+code+text.slice(offset);
  text=text.replace(/from\s*['"]@playwright\/test['"]/g,"from './visual-fixture'");
  parse(text,{sourceType:'module',plugins:['typescript'],sourceFilename:file});
  fs.writeFileSync(file,"import {visualCheckpoint} from './visual-fixture';\n"+text);
}
