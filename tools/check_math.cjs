const fs=require('fs');
const katex=require('katex');
const md=require('markdown-it')({html:true}).use(require('markdown-it-texmath'),{engine:katex,delimiters:'dollars'});
const path=require('path');
const root=path.join(__dirname,'..','毕业论文初稿')+path.sep;
let results=[],errors=[];
for(const file of fs.readdirSync(root).filter(x=>x.endsWith('.md')&&(x.startsWith('第')||x==='全文.md'||x==='摘要.md'))){
 const src=fs.readFileSync(root+file,'utf8');
 const blocks=[...src.matchAll(/\$\$([\s\S]*?)\$\$/g)].map(m=>({tex:m[1],display:true}));
 const remaining=src.replace(/\$\$[\s\S]*?\$\$/g,'');
 const inline=[...remaining.matchAll(/(?<!\$)\$(?!\$)([^$\n]*?)\$(?!\$)/g)].map(m=>({tex:m[1],display:false}));
 for(const math of [...blocks,...inline]){try{katex.renderToString(math.tex,{throwOnError:true,displayMode:math.display,strict:'error'});}catch(e){errors.push({file,message:e.message});}}
 const html=md.render(src);
 const rendered=(html.match(/class="katex"/g)||[]).length;
 const expected=blocks.length+inline.length;
 if(rendered!==expected||html.includes('katex-error'))errors.push({file,expected,rendered,error:'Markdown math rendering mismatch'});
 results.push({file,math_expressions:expected,rendered,images:(html.match(/<img /g)||[]).length});
}
const report={results,errors};
fs.writeFileSync(path.join(__dirname,'..','python_test','reports','thesis_math.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report,null,2));
process.exitCode=errors.length?1:0;
