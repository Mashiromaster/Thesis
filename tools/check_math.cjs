const fs=require('fs');
const katex=require('katex');
const md=require('markdown-it')({html:true}).use(require('markdown-it-texmath'),{engine:katex,delimiters:'dollars'});
const path=require('path');
const root=path.join(__dirname,'..','毕业论文初稿')+path.sep;
// GitHub turns \tag into mlabeledtr, which can stack individual symbols in Chromium.
const unsafeTeX=/\\(?:operatorname|tag)\b|(?<!\\)\\[,;!{}]|\*|\\\\[ \t]+\S/;
const cjkPunctuation=/[，。；：、（）／]/;
let results=[],errors=[];
for(const file of fs.readdirSync(root).filter(x=>x.endsWith('.md')&&(x.startsWith('第')||x.startsWith('附录')||x==='全文.md'||x==='摘要.md'||x==='主要符号对照表.md'||x==='双光梳实验_暂存.md'))){
 const src=fs.readFileSync(root+file,'utf8');
 const formulas=[...src.matchAll(/\$\$([\s\S]*?)\$\$|(?<!\$)\$(?!\$)([^$\n]+?)\$(?!\$)/g)];
 for(const math of formulas){
  const display=math[1]!==undefined;
  const tex=math[1]??math[2];
  const line=src.slice(0,math.index).split('\n').length;
  const unsafe=tex.match(unsafeTeX);
  if(unsafe)errors.push({file,line,message:'GitHub-incompatible TeX: '+unsafe[0]});
  if(!display&&cjkPunctuation.test(src.charAt(math.index-1)))errors.push({file,line,message:'Put a space before inline math after Chinese punctuation'});
  try{katex.renderToString(tex,{throwOnError:true,displayMode:display,strict:'error'});}catch(e){errors.push({file,line,message:e.message});}
 }
 const html=md.render(src);
 const rendered=(html.match(/class="katex"/g)||[]).length;
 const displays=formulas.filter(match=>match[1]!==undefined).length;
 const labels=[...html.matchAll(/<mtext>\((\d+\.\d+|[A-Z]-\d+)\)<\/mtext>/g)].map(m=>m[1]);
 const expectedLabels=[...src.matchAll(/^\\qquad\\text\{\((\d+\.\d+|[A-Z]-\d+)\)\}$/gm)].map(m=>m[1]);
 if(labels.length!==displays||labels.join()!==expectedLabels.join()||html.includes('<mlabeledtr'))
  errors.push({file,displays,numbers:labels.length,error:'Display equation number rendering mismatch'});
 const expected=formulas.length;
 if(rendered!==expected||html.includes('katex-error'))errors.push({file,expected,rendered,error:'Markdown math rendering mismatch'});
 const table_previews=(html.match(/<img src="tables\//g)||[]).length;
 const images=(html.match(/<img /g)||[]).length-table_previews;
 results.push({file,math_expressions:expected,rendered,numbered_displays:labels.length,images,table_previews});
}
const report={results,errors};
fs.writeFileSync(path.join(__dirname,'..','python_test','reports','thesis_math.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report,null,2));
process.exitCode=errors.length?1:0;
