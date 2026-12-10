// trilha sintetizada do zero (sem amostra de terceiros), 120 BPM, 12 s
const fs=require('fs'); const SR=48000, D=Number(process.argv[2]||12), N=Math.round(SR*D), B=0.5;
const L=new Float32Array(N), R=new Float32Array(N); const m=n=>440*2**((n-69)/12);
let sd=7; const rnd=()=>((sd=(sd*1103515245+12345)%2147483648)/2147483648)*2-1;
function tom(t0,dur,f,a,{at=.01,rel=.2,type='sin',pan=0}={}){const s0=Math.floor(t0*SR),n=Math.floor((dur+rel)*SR);
 for(let i=0;i<n&&s0+i<N;i++){const t=i/SR,e=t<at?t/at:t<dur?1:Math.max(0,1-(t-dur)/rel);const ph=f*t;
 let v=type==='tri'?1-4*Math.abs(Math.round(ph-.25)-(ph-.25)):type==='saw'?2*(ph-Math.floor(ph+.5)):Math.sin(2*Math.PI*ph);
 v*=a*e;L[s0+i]+=v*(1-Math.max(0,pan));R[s0+i]+=v*(1+Math.min(0,pan));}}
function kick(t0,a){const s0=Math.floor(t0*SR);for(let i=0;i<SR*.4&&s0+i<N;i++){const t=i/SR,v=Math.sin(2*Math.PI*(48*t+3.9*(1-Math.exp(-t*28))))*Math.exp(-t*7)*a;L[s0+i]+=v;R[s0+i]+=v;}}
function hat(t0,a){const s0=Math.floor(t0*SR);let p=0;for(let i=0;i<SR*.05&&s0+i<N;i++){const w=rnd(),v=(w-p*.6)*a*Math.exp(-i/SR*120);p=w;L[s0+i]+=v;R[s0+i]+=v;}}
const AC=[[48,55,60,64,67,74],[45,52,57,60,64,71],[41,48,57,60,65,69],[43,50,55,59,62,67]];
for(let c=0;c<Math.ceil(D/2);c++){const t=c*2,ac=AC[c%4];ac.forEach((n,k)=>tom(t,1.95,m(n),.028,{type:'saw',at:.4,rel:.6,pan:k%2?.35:-.35}));tom(t,1.9,m(ac[0]-12),.12,{type:'tri',rel:.1});}
for(let b=0;b*B<D;b++){const t=b*B;if(t>=1){kick(t,b%2?0:.5);hat(t+B/2,.07);}
 for(let s=0;s<4;s++){const ac=AC[Math.floor(t/2)%4];if(t>=2)tom(t+s*B/4,.05,m(ac[(b*4+s)%ac.length]+12),.025,{type:'tri',at:.002,rel:.15,pan:s%2?.4:-.4});}}
tom(D-2.5,.1,m(72),.05,{rel:1.8});tom(D-2.5,.1,m(76),.05,{rel:1.8});tom(D-2.5,.1,m(79),.05,{rel:1.8});
// fade
for(let i=0;i<N;i++){const t=i/SR,g=Math.min(1,t/0.4)*Math.min(1,(D-t)/1.2);L[i]*=g;R[i]*=g;}
const b=Buffer.alloc(44+N*4);b.write('RIFF',0);b.writeUInt32LE(36+N*4,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(2,22);b.writeUInt32LE(SR,24);b.writeUInt32LE(SR*4,28);b.writeUInt16LE(4,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(N*4,40);
for(let i=0;i<N;i++){b.writeInt16LE(Math.round(Math.max(-1,Math.min(1,L[i]))*32767),44+i*4);b.writeInt16LE(Math.round(Math.max(-1,Math.min(1,R[i]))*32767),46+i*4);}
fs.writeFileSync(__dirname+'/audio/trilha-'+D+'.wav',b);
