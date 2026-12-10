const { chromium } = require('playwright'); const http=require('http'),fs=require('fs'),path=require('path');
const R=__dirname, M={'.html':'text/html','.js':'text/javascript','.png':'image/png','.webp':'image/webp','.woff2':'font/woff2'};
global.window={}; eval(fs.readFileSync(R+'/dados.js','utf8')); const DIAS=window.DIAS;
const srv=http.createServer((q,s)=>{const f=path.join(R,decodeURIComponent(new URL(q.url,'http://x').pathname));if(!fs.existsSync(f)){s.writeHead(404).end();return}s.writeHead(200,{'content-type':M[path.extname(f)]||'x'});s.end(fs.readFileSync(f))});
srv.listen(0,async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920}});const erros=[];p.on('pageerror',e=>erros.push(e.message));
fs.mkdirSync(R+'/png',{recursive:true});
for(const D of DIAS){const ss=['capa',...D.listas.map((_,i)=>'l'+i),'fecho','story'];
 for(const s of ss){await p.goto(`http://127.0.0.1:${srv.address().port}/arte.html?d=${D.n}&s=${s}`);await p.evaluate(()=>window.pronto);
  const fora=await p.evaluate(()=>{const lim=document.querySelector('.claro')?1580:1500;return [...document.querySelectorAll('h1,.sub,.itens,.chips,.nota,.janela,.rodape')].map(e=>[e.className||e.tagName,Math.round(e.getBoundingClientRect().bottom)]).filter(x=>x[1]>lim)});
  const sobre=await p.evaluate(()=>{const els=[...document.querySelectorAll('h1,.sub,.itens,.chips,.nota,.janela,.rodape,.frente')].map(e=>[e.className||e.tagName,e.getBoundingClientRect()]);const r=[];for(let i=0;i<els.length;i++)for(let j=i+1;j<els.length;j++){const a=els[i][1],c=els[j][1];if(a.top<c.bottom-2&&c.top<a.bottom-2)r.push(els[i][0]+'/'+els[j][0])}return r});
  if(fora.length||sobre.length)console.log(D.n,s,'FORA',JSON.stringify(fora),'SOBREPOE',JSON.stringify(sobre));
  await p.screenshot({path:`${R}/png/d${D.n}-${s}.png`});}}
if(erros.length)console.log('ERROS',erros);await b.close();srv.close();});
