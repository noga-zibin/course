// Insert checkpoints in a CI-only copy of the existing acceptance journeys.
// Keep all original assertions, hooks and fixtures intact.
const fs=require('node:fs');
const ts=require('../../frontends/portal/node_modules/typescript');
const root='frontends/portal/e2e';
for(const name of fs.readdirSync(root).filter(n=>n.endsWith('.spec.ts'))){
  const file=root+'/'+name;
  let text=fs.readFileSync(file,'utf8');
  const source=ts.createSourceFile(file,text,ts.ScriptTarget.Latest,true);
  const inserts=[];
  function visit(node){
    if(ts.isExpressionStatement(node)&&ts.isBlock(node.parent)&&ts.isAwaitExpression(node.expression)){
      const call=node.getText(source);
      const assertion=/^await\s+expect\s*\([\s\S]*\)\.(not\.)?to(Be(Visible|Enabled|Checked|Disabled|Focused|InViewport|Hidden)|Have(Text|Value|Count)|ContainText)\(/;
      const interaction=/\.(click|tap|fill|check|uncheck|press|selectOption|setInputFiles|goto|reload|goBack|setViewportSize)\(/;
      if(assertion.test(call)||interaction.test(call)){
        const line=source.getLineAndCharacterOfPosition(node.getStart(source)).line+1;
        inserts.push([node.end,';await visualCheckpoint('+line+');']);
      }
    }
    ts.forEachChild(node,visit);
  }
  visit(source);
  for(const [offset,code] of inserts.reverse())text=text.slice(0,offset)+code+text.slice(offset);
  text=text.replace(/from\s*['"]@playwright\/test['"]/g,"from './visual-fixture'");
  fs.writeFileSync(file,"import {visualCheckpoint} from './visual-fixture';\n"+text);
}
