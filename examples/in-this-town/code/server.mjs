// Serves this folder and saves the frames the page sends back. Usage: node server.mjs <outdir> <query>
import http from 'http'; import fs from 'fs'; import path from 'path'; import {spawn} from 'child_process'; import os from 'os';
const out=path.resolve(process.argv[2]), query=process.argv[3]||''; fs.mkdirSync(out,{recursive:true});
const types={'.html':'text/html','.js':'text/javascript','.ttf':'font/ttf'};
let chrome; const t0=Date.now(); let n=0;
const s=http.createServer((q,r)=>{
  const u=new URL(q.url,'http://x');
  if(q.method==='POST'){const b=[];q.on('data',d=>b.push(d));q.on('end',()=>{
    if(u.pathname==='/log'){console.log(Buffer.concat(b).toString());}
    else if(u.pathname==='/done'){console.log(`done ${n} frames in ${((Date.now()-t0)/1000).toFixed(1)} s`);r.end();chrome.kill();setTimeout(()=>process.exit(0),300);return;}
    else {fs.writeFileSync(path.join(out,path.basename(u.pathname)),Buffer.concat(b));n++;}
    r.end();});return;}
  const f=path.join(process.cwd(),path.normalize(u.pathname));
  if(!fs.existsSync(f)||fs.statSync(f).isDirectory()){r.statusCode=404;r.end();return;}
  r.setHeader('content-type',types[path.extname(f)]||'application/octet-stream');fs.createReadStream(f).pipe(r);
}).listen(0,'127.0.0.1',()=>{
  const p=s.address().port, prof=fs.mkdtempSync(path.join(os.tmpdir(),'town-'));
  chrome=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless=new','--use-angle=metal','--no-first-run','--mute-audio',`--user-data-dir=${prof}`,`http://127.0.0.1:${p}/index.html?${query}`],{stdio:'ignore'});
});
setTimeout(()=>{console.log('timeout');chrome&&chrome.kill();process.exit(1)},540000);
