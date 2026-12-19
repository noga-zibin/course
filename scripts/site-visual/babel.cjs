// Used only by the isolated visual coverage export. Give every JSX call site
// a stable location. Components that return null or render off-screen won't
// count unless a visible descendant is found by the screenshot collector.
const fs=require('node:fs');
const path=require('node:path');
const portal=__dirname;
const inventory=path.join(portal,'../../evidence/inventory');
fs.mkdirSync(inventory,{recursive:true});
const relative=file=>path.relative(portal,file);
function save(file,kind,value){
  fs.writeFileSync(path.join(inventory,relative(file).replaceAll('/','_')+'.'+kind+'.json'),JSON.stringify(value));
}
module.exports={
  presets:['babel-preset-expo'],
  plugins:[
    ['istanbul',{cwd:portal,include:['src/**/*.{ts,tsx,js,jsx}','index.ts'],extension:['.ts','.tsx','.js','.jsx'],
      onCover(filename,coverage){save(filename,'coverage',coverage);}}],
    function visualSites({types:t}){
      return {visitor:{
        Program:{enter(_,state){state.sites={};},exit(_,state){
          if(Object.keys(state.sites).length)save(state.filename,'jsx',state.sites);
        }},
        JSXOpeningElement(nodePath,state){
          const file=relative(state.filename);
          if(!file.startsWith('src/')||!nodePath.node.loc)return;
          const {line,column}=nodePath.node.loc.start;
          const id=file+':'+line+':'+column;
          const tag=nodePath.get('name').toString();
          state.sites[id]=tag;
          nodePath.node.attributes.push(t.jsxAttribute(t.jsxIdentifier('data-bp-site'),t.stringLiteral(id)));
        },
      }};
    },
  ],
};
