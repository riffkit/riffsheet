import * as THREE from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
const Q=new URLSearchParams(location.search);
const W=+(Q.get('w')||1080), H=Math.round(W*16/9), FPS=24, FRAMES=289, N=+(Q.get('n')||48);
const log=m=>fetch('/log',{method:'POST',body:String(m)});
addEventListener('error',e=>log('ERR '+e.message+' '+e.lineno)); addEventListener('unhandledrejection',e=>log('REJ '+(e.reason?.stack||e.reason)));

// ---- the measured structure: shot starts and captions, in seconds ----
const CUT=[0,3.458,5.875,8.542];
const CAPS=[[0.583,3.083,['In this town, everybody','wears a bucket.'],.478],[4.0,5.083,['Even the mailman.'],.242],
            [7.417,8.375,['Even the dog.'],.505],[10.75,99,['Except me.'],.685]];

const renderer=new THREE.WebGLRenderer({antialias:false,preserveDrawingBuffer:true});
renderer.setPixelRatio(1); renderer.setSize(W,H); document.body.append(renderer.domElement);
renderer.shadowMap.enabled=true; renderer.shadowMap.type=THREE.PCFShadowMap;
const rnd=(s=>()=>((s=Math.imul(s^s>>>15,1|s),s^=s+Math.imul(s^s>>>7,61|s),((s^s>>>14)>>>0)/4294967296)))(7);
const clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)), ease=x=>{x=clamp(x);return x*x*(3-2*x)}, lerp=(a,b,k)=>a+(b-a)*k;

// ---- materials ----
const C={skin:0xe9b98c,bucket:0xf7a312,green:0x1d8a35,blue:0x1553bd,red:0xcf2a20,maroon:0x8e2331,teal:0x1f6a63,brown:0x5a3322,navy:0x14346e,shoe:0x1a1a1d,
  hair:0x5a2c20,blond:0xe7c77b,dog:0x7d4526,dogDark:0x5e311a,leaf:0x58a332,leaf2:0x3f8a2a,trunk:0x5b3a26,stone:0xb9bcc0,paper:0xf6f5f0};
const mats=new Map();
const plastic=(c,o={})=>{const k=c+JSON.stringify(o); if(!mats.has(k)) mats.set(k,new THREE.MeshPhysicalMaterial({color:c,roughness:.42,clearcoat:.55,clearcoatRoughness:.28,...o})); return mats.get(k)};
const matte=c=>plastic(c,{roughness:.85,clearcoat:0});
const box=(w,h,d,m,r=.03)=>{const g=new THREE.Mesh(new RoundedBoxGeometry(w,h,d,4,Math.min(r,w/2.01,h/2.01,d/2.01)),m); g.castShadow=g.receiveShadow=true; return g};
const at=(o,x,y,z)=>(o.position.set(x,y,z),o);

function bucket(s=1){
  const g=new THREE.Group(), m=plastic(C.bucket,{roughness:.32,clearcoat:.8,side:THREE.DoubleSide});
  const pts=[[0,.40],[.150,.40],[.165,.392],[.172,.378],[.236,.05],[.262,.048],[.268,.036],[.268,.006],[.262,0],[.238,0],[.232,.01],[.165,.36],[0,.37]].map(p=>new THREE.Vector2(p[0],p[1]));
  const b=new THREE.Mesh(new THREE.LatheGeometry(pts,48),m); b.castShadow=b.receiveShadow=true; g.add(b);
  const ring=new THREE.Mesh(new THREE.TorusGeometry(.171,.006,8,48),m); ring.rotation.x=Math.PI/2; ring.position.y=.37; g.add(ring);
  g.scale.setScalar(s); return g;
}
function face(head,w,h,d,o={}){
  const wht=plastic(0xffffff,{roughness:.3}), blk=plastic(0x0b0b0c,{roughness:.2});
  const ey=o.eyeY??.03, ex=o.eyeX??.085, r=o.r??.022;
  head.userData.eyes=[];
  for(const s of[-1,1]){const e=new THREE.Group();
    const a=new THREE.Mesh(new THREE.SphereGeometry(r*1.38,24,16),wht), b=new THREE.Mesh(new THREE.SphereGeometry(r,24,16),blk);
    a.scale.set(1,1.15,.25); b.scale.set(1,1.2,.3); b.position.z=r*.28; e.add(a,b); at(e,s*ex,ey,d/2+.001); head.add(e); head.userData.eyes.push(e);}
  const m=box(o.mw??.1,.011,.012,blk,.005); at(m,0,ey-(o.mouth??.1),d/2+.001); head.add(m);
}
// Arms and legs are single rigid blocks, or two blocks solved to a target when a hand has to reach something.
function limb(w,l,d,m,end){const g=new THREE.Group(); const a=box(w,l,d,m,.045); a.position.y=-l/2; g.add(a); if(end){end.position.y=-l-.02;g.add(end)} return g}
function person(o){
  const g=new THREE.Group(), top=plastic(o.top), leg=plastic(o.legs??C.navy), skin=plastic(C.skin,{roughness:.5,clearcoat:.3});
  const body=new THREE.Group(); g.add(body);
  const LH=.62, TH=.56, TW=.42, TD=.24;
  const L=[-1,1].map(s=>{const f=box(.15,.075,.25,plastic(o.shoes??C.shoe),.03); f.position.z=.04; const l=limb(.15,LH-.05,.17,o.dress?skin:leg,f); at(l,s*.1,LH,0); body.add(l); return l});
  if(o.dress){const sk=new THREE.Mesh(new THREE.CylinderGeometry(.235,.33,TH+.22,4,1),top); sk.rotation.y=Math.PI/4; sk.scale.set(1.12,1,.72); at(sk,0,LH+TH/2-.11,0); sk.castShadow=sk.receiveShadow=true; const t=box(TW,TH*.6,TD+.02,top,.05); at(t,0,LH+TH*.7,0); body.add(t,sk)}
  else {body.add(at(box(TW,TH+.08,TD,top,.05),0,LH+TH/2-.02,0)); if(o.coat) body.add(at(box(TW+.03,.3,TD+.03,top,.04),0,LH-.02,0))}
  const neck=box(.14,.08,.12,skin,.03); at(neck,0,LH+TH+.03,0); body.add(neck);
  const A=[-1,1].map(s=>{const hand=box(.125,.13,.14,skin,.045); const a=limb(.125,o.shortSleeve?.2:.42,.16,top,o.shortSleeve?null:hand);
    if(o.shortSleeve){const f=box(.108,.3,.13,skin,.04); f.position.y=-.3; hand.position.y=-.46; a.add(f,hand)}
    at(a,s*(TW/2+.075),LH+TH-.01,0); a.rotation.z=s*.05; body.add(a); return a});
  const head=new THREE.Group(); at(head,0,LH+TH+.06,0); body.add(head);
  const hw=.40,hh=.36,hd=.36, sk=box(hw,hh,hd,skin,.055); sk.position.y=hh/2; head.add(sk);
  const fg=new THREE.Group(); fg.position.y=hh/2; head.add(fg); face(fg,hw,hh,hd,o.face);
  if(o.hair){const m=plastic(o.hair,{roughness:.3,clearcoat:.8}); head.add(at(box(hw+.03,.06,hd+.03,m,.028),0,hh-.02,0)); head.add(at(box(hw+.03,.2,.09,m,.03),0,hh-.1,-hd/2+.03)); const len=o.bob?.36:.13, dy=o.bob?.17:.08; for(const s of[-1,1]) head.add(at(box(.05,len,o.bob?.26:.2,m,.02),s*(hw/2+.006),hh-dy,-.06)); if(o.bob){head.add(at(box(hw+.05,.4,.1,m,.04),0,hh-.19,-hd/2)); head.add(at(box(hw-.02,.075,.05,m,.02),0,hh-.035,hd/2+.005))}}
  if(o.cap){const m=plastic(C.navy); head.add(at(box(hw+.03,.09,hd+.03,m,.03),0,hh+.01,0)); head.add(at(box(hw*.95,.025,.16,m,.012),0,hh-.02,hd/2+.07))}
  if(o.bucket!==false){const b=bucket(o.bs??1); at(b,0,hh-(o.cap?-.03:.035),0); b.rotation.x=o.tilt??-.03; head.add(b)}
  Object.assign(g.userData,{L,A,head,body,face:fg,LH,TH});
  g.userData.walk=(ph,k=1)=>{L[0].rotation.x=Math.sin(ph)*.52*k; L[1].rotation.x=-Math.sin(ph)*.52*k; A[0].rotation.x=-Math.sin(ph)*.42*k; A[1].rotation.x=Math.sin(ph)*.42*k; body.position.y=-.06*k*Math.abs(Math.sin(ph))+0; head.rotation.y=Math.sin(ph)*.03*k};
  return g;
}
// two-block arm that reaches a world point
function reachArm(sleeve,hand,o={}){
  const g=new THREE.Group(), U=o.u??.25, F=o.f??.25;
  const up=box(.125,U+.09,.15,sleeve,.05), fo=box(.115,F+.08,.135,o.fore??sleeve,.05), h=box(.12,.11,.13,hand,.045); g.add(up,fo,h);
  const v=(a)=>new THREE.Vector3().copy(a), Y=new THREE.Vector3(0,-1,0);
  g.userData.solve=(S,T,pole)=>{const d=T.clone().sub(S), D=clamp(d.length(),.05,U+F-.002); d.normalize();
    const a=(U*U-F*F+D*D)/(2*D), hgt=Math.sqrt(Math.max(0,U*U-a*a)); const p=pole.clone().addScaledVector(d,-pole.dot(d)).normalize();
    const E=S.clone().addScaledVector(d,a).addScaledVector(p,hgt), X=S.clone().addScaledVector(d,D);
    const put=(m,A,B)=>{m.position.copy(A).add(B).multiplyScalar(.5); m.quaternion.setFromUnitVectors(Y,B.clone().sub(A).normalize())};
    put(up,S,E); put(fo,E,X); h.position.copy(X).addScaledVector(X.clone().sub(E).normalize(),.05); h.quaternion.copy(fo.quaternion); return h.position.clone()};
  return g;
}
function tree(h=2.6,s=1,seed=0){const g=new THREE.Group(); g.add(at(box(.34*s,h*.55,.34*s,matte(C.trunk),.03),0,h*.275,0));
  const a=[[0,.72,0,1.5,.8],[.45,.6,.2,.9,.62],[-.5,.66,-.1,.95,.6],[.1,.98,-.1,1.05,.55],[-.2,.62,.5,.85,.55]];
  a.forEach((p,i)=>g.add(at(box(p[3]*s,p[4]*s*1.1,p[3]*s,plastic((i+seed)%2?C.leaf:C.leaf2,{roughness:.6,clearcoat:.2}),.09*s),p[0]*s,h*p[1],p[2]*s))); return g}
const glass=plastic(0x2e6c9e,{roughness:.08,clearcoat:1,metalness:.1});
function house(w,h,d,c,trim=0xf1e6d6){const g=new THREE.Group(); g.add(at(box(w,h,d,matte(c),.03),0,h/2,0)); g.add(at(box(w+.24,.2,d+.24,matte(trim),.04),0,h+.06,0));
  const cols=Math.max(2,Math.round(w/1.25)), rows=Math.max(1,Math.round(h/1.6));
  for(let r=0;r<rows;r++)for(let i=0;i<cols;i++){const x=(i-(cols-1)/2)*(w/cols), y=(r+.58)*(h/rows);
    if(r===0&&i===Math.floor(cols/2)){g.add(at(box(.78,1.35,.1,matte(0x8a5a35),.02),x,.68,d/2+.02));continue}
    g.add(at(box(.78,.82,.1,matte(trim),.02),x,y,d/2+.01)); g.add(at(box(.6,.64,.06,glass,.01),x,y,d/2+.05)); g.add(at(box(.04,.64,.03,matte(trim),.01),x,y,d/2+.09)); g.add(at(box(.9,.08,.2,matte(trim),.02),x,y-.44,d/2+.06))}
  return g}
function paving(sc,z0,z1,x0,x1,size=2,joint=.05){const base=new THREE.Mesh(new THREE.PlaneGeometry(200,200),matte(0x2c2d31)); base.rotation.x=-Math.PI/2; base.position.y=-.03; base.receiveShadow=true; sc.add(base);
  const geo=new RoundedBoxGeometry(size-joint,.1,size-joint,3,.018), cs=[0xa9a6a4,0x9f9d9d,0xb0adaa,0x989799]; const list=[[],[],[],[]];
  for(let x=x0;x<=x1;x+=size)for(let z=z0;z<=z1;z+=size) list[Math.floor(rnd()*4)].push([x,z]);
  list.forEach((l,i)=>{const im=new THREE.InstancedMesh(geo,plastic(cs[i],{roughness:.55,clearcoat:.12}),l.length); const m=new THREE.Matrix4(); l.forEach((p,j)=>im.setMatrixAt(j,m.makeTranslation(p[0],-.05,p[1]))); im.receiveShadow=true; im.frustumCulled=false; sc.add(im)})}

// ---- lights and sky, shared by every shot ----
function stage(sunDir,o={}){
  const sc=new THREE.Scene();
  const sky=new THREE.Mesh(new THREE.SphereGeometry(150,32,24),new THREE.ShaderMaterial({side:THREE.BackSide,depthWrite:false,uniforms:{},vertexShader:'varying vec3 p;void main(){p=normalize(position);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader:'varying vec3 p;void main(){float h=clamp(p.y,0.,1.);vec3 a=vec3(.40,.74,.95),b=vec3(.02,.19,.56);gl_FragColor=vec4(mix(a,b,pow(h,.55))*1.05,1.);}'})); sc.add(sky);
  const sun=new THREE.DirectionalLight(0xfff0d8,o.sun??3.4), dome=new THREE.DirectionalLight(0xd6e8ff,o.dome??2.3); const S=o.span??12;
  for(const l of[sun,dome]){l.castShadow=true; l.shadow.mapSize.set(2048,2048); Object.assign(l.shadow.camera,{left:-S,right:S,top:S,bottom:-S,near:.5,far:80}); l.shadow.bias=-.0004; l.shadow.normalBias=.012; sc.add(l,l.target)}
  sc.add(new THREE.HemisphereLight(0xbfdcff,0xb7a58f,o.fill??.55));
  const pm=new THREE.PMREMGenerator(renderer), es=new THREE.Scene(); es.add(sky.clone()); const gnd=new THREE.Mesh(new THREE.CircleGeometry(100,24),new THREE.MeshBasicMaterial({color:0x8f8b86})); gnd.rotation.x=-Math.PI/2; gnd.position.y=-1; es.add(gnd);
  const lamp=new THREE.Mesh(new THREE.SphereGeometry(6,16,12),new THREE.MeshBasicMaterial({color:new THREE.Color(14,13,11)})); lamp.position.copy(sunDir).normalize().multiplyScalar(60); es.add(lamp);
  sc.environment=pm.fromScene(es,.02).texture; sc.environmentIntensity=o.env??.42;
  sc.userData={sun,dome,sunDir:sunDir.clone().normalize(),center:o.center??new THREE.Vector3(0,0,0)}; return sc}

const V=(x,y,z)=>new THREE.Vector3(x,y,z);
const shots=[];
// ---- shot 1: the square ----
{ const sc=stage(V(-.75,.95,.35),{span:15,center:V(0,0,-7)}); paving(sc,-40,10,-31,31,2.1);
  const hs=[[0xd99a8e,5,3.6],[0x7fa7c9,4.2,3.2],[0xe4c79a,4.6,4],[0x9bb58c,5.2,3.3],[0xc98b9b,4.4,3.8],[0x8d9fd0,5,3.2],[0xe0a77a,4.4,3.6]]; let x=-17; hs.concat(hs).slice(0,8).forEach(h=>{sc.add(at(house(h[1],h[2],3,h[0]),x+h[1]/2,0,-36)); x+=h[1]+.35});
  for(let i=0;i<13;i++) sc.add(at(tree(2.9+rnd()*.9,1.05+rnd()*.25,i),-15+i*2.5+rnd()*.8,0,-31.5-rnd()*1.6));
  const P=[]; const add=(o,x0,v,z,ph=0)=>{const p=person(o); p.rotation.y=v>0?Math.PI/2:-Math.PI/2; sc.add(p); P.push({p,x0,v,z,ph})};
  add({top:C.green,legs:C.brown,coat:1},-2.0,.72,-1.0,.4); add({top:C.blue,legs:C.blue,coat:1},1.25,-.66,-.1,1.7);
  const cols=[C.maroon,C.teal,C.blue,C.red,C.green,0x37404a,C.maroon,C.blue,C.red,C.teal,C.green,C.maroon,C.blue,C.red];
  const far=[[-1.9,.5,-5.2],[-2.9,.55,-7],[3.1,-.62,-5.6],[2.6,-.5,-9],[-.4,.45,-11],[.9,-.5,-12.5],[-4.4,.6,-9.5],[4.9,-.6,-8],[-6,.62,-13],[6.5,-.55,-14],[.2,.5,-16],[-3.2,-.5,-17],[3.6,.5,-18],[-1.2,-.55,-20]];
  far.forEach((f,i)=>add({top:cols[i],legs:i%3?C.brown:C.navy,coat:i%2,dress:i%5===3,shortSleeve:i%5===3},f[0],f[1],f[2],i*1.3));
  shots.push({sc,fov:42,focus:8.2,lens:.012,cam:(t,c)=>{const k=ease(t/1.7); c.position.set(0,1.13,lerp(7.35,7.95,k)); return V(0,1.16,-10)},
    pose:t=>P.forEach(a=>{a.p.position.set(a.x0+a.v*t,0,a.z); a.p.userData.walk(a.ph+t*Math.abs(a.v)*8.2)})}) }
// ---- shot 2: the mailman ----
{ const sc=stage(V(-.65,.9,.95),{span:5,center:V(0,1,0),sun:3.1}); paving(sc,-4,6,-7,7,1.4);
  const wall=matte(0x9fae84), wood=plastic(0xb98a3e,{roughness:.6,clearcoat:.2}), trim=matte(0xc98468); const w=new THREE.Group(); at(w,0,0,-1.75); sc.add(w);
  w.add(at(box(9,5,.3,wall,.02),0,2.5,-.15)); w.add(at(box(9,.26,.42,trim,.03),0,2.62,.06));
  for(const x of[-1.5,0,1.5]){w.add(at(box(1.0,.9,.1,matte(0xe9dcc4),.02),x,3.35,.02)); w.add(at(box(.84,.76,.08,glass,.01),x,3.35,.05)); w.add(at(box(.04,.76,.05,matte(0xe9dcc4),.01),x,3.35,.09)); w.add(at(box(1.16,.1,.26,trim,.03),x,2.86,.1))}
  for(let i=0;i<20;i++){const m=plastic(i%2?0xf4efe6:0xd9785a,{roughness:.6,clearcoat:.15}); const s=box(.27,.03,.72,m,.012); s.rotation.x=.42; at(s,-2.56+i*.27,2.42,.42); w.add(s); const f=new THREE.Mesh(new THREE.CylinderGeometry(.135,.135,.03,24,1,false,Math.PI/2,Math.PI),m); f.rotation.set(Math.PI/2,0,0); f.castShadow=true; at(f,-2.56+i*.27,2.27,.745); f.rotation.set(Math.PI/2,Math.PI,0); w.add(f)}
  for(const s of[-1,1]){const d=new THREE.Group(); at(d,s*.52,0,.04); d.add(at(box(1.0,2.15,.1,wood,.02),0,1.075,0)); d.add(at(box(.7,1.05,.06,glass,.01),0,1.4,.045)); d.add(at(box(.7,.5,.05,plastic(0xcfa25a,{roughness:.6,clearcoat:.2}),.02),0,.45,.045)); d.add(at(box(.05,.34,.06,plastic(0x7a5422),.02),-s*.42,1.08,.09)); w.add(d)}
  const F=person({top:C.red,dress:1,shortSleeve:1,hair:C.blond,bob:1,bs:.93}), M=person({top:C.blue,legs:C.blue,coat:1,cap:1,tilt:-.02,bs:.93}); at(F,-.50,0,0); at(M,.50,0,.0); F.rotation.y=.95; M.rotation.y=-.95; sc.add(F,M);
  const badge=box(.07,.07,.012,plastic(0xffffff),.01); at(badge,.11,1.06,.128); M.userData.body.add(badge);
  const col=new THREE.Mesh(new THREE.ConeGeometry(.07,.09,3),plastic(0xffffff)); col.rotation.set(Math.PI,Math.PI,0); col.scale.z=.25; at(col,0,1.135,.122); M.userData.body.add(col);
  F.userData.A[1].visible=false; M.userData.A[0].visible=false; M.userData.A[0].visible=false;
  const skin=plastic(C.skin,{roughness:.5,clearcoat:.3}), aM=reachArm(plastic(C.blue),skin), aF=reachArm(plastic(C.red),skin,{fore:skin}); sc.add(aM,aF);
  // the arm nearest the other person is the one that reaches
  const env=new THREE.Group(); const pap=plastic(C.paper,{roughness:.7,clearcoat:0}); env.add(box(.34,.012,.22,pap,.004)); const ln=matte(0xb9b4aa); for(const s of[-1,1]){const l=box(.2,.003,.004,ln,.001); l.rotation.y=s*.62; at(l,s*.083,.0075,-.05); env.add(l)} sc.add(env);
  const sh=(P,i)=>P.localToWorld(P.userData.A[i].position.clone()); 
  shots.push({sc,fov:30,focus:4.65,lens:.02,cam:(t,c)=>{c.position.set(0,1.36,4.8); return V(0,1.39,0)},
    pose:t=>{F.updateMatrixWorld(true);M.updateMatrixWorld(true); const sM=sh(M,0), sF=sh(F,1);
      const give=ease((t-.05)/.6), take=ease((t-.45)/.5), back=ease((t-1.35)/.55), draw=ease((t-1.3)/.5);
      const rest=V(.2,.66,.24), mid=V(.09,1.0,.2), end=V(.24,.7,.2); let tm=rest.clone().lerp(mid,give).lerp(end,back);
      const f0=V(-.24,.7,.22), f1=V(-.13,.965,.24), f2=V(-.2,1.0,.26); let tf=f0.clone().lerp(f1,take).lerp(f2,draw);
      const hM=aM.userData.solve(sM,tm,V(.35,-1,.25)), hF=aF.userData.solve(sF,tf,V(-.35,-1,.25));
      const inM=hM.clone().add(V(-.13,.055,.02)), inF=hF.clone().add(V(.12,.085,.02)), k=ease((t-1.15)/.3); env.position.copy(inM.lerp(inF,k));
      env.rotation.set(lerp(lerp(1.0,.12,give),.95,draw),lerp(.1,.05,k),lerp(lerp(-.9,-.05,give),.12,draw));
      M.userData.head.rotation.set(.1*give*(1-back),.18,0); F.userData.head.rotation.set(.16*draw,-.12,0); M.userData.body.position.y=.006*Math.sin(t*3); F.userData.body.position.y=.006*Math.sin(t*3+1)}}) }
// ---- shot 3: the dog ----
{ const sc=stage(V(.8,1.0,.45),{span:7,center:V(0,0,-3),sun:3.6}); paving(sc,-40,6,-17,17,1.7);
  const grass=matte(0x5fa838); for(const s of[-1,1]){sc.add(at(box(8,.12,60,grass,.03),s*5.15,.02,-22)); for(let i=0;i<26;i++) sc.add(at(box(.24,.2,1.55,matte(C.stone),.03),s*1.1,.04,4-i*1.6))}
  for(let i=0;i<9;i++){sc.add(at(tree(3.4+rnd(),1.5,i),-2.2-rnd()*.7,0,-2.2-i*3.1)); sc.add(at(tree(3.4+rnd(),1.5,i+1),2.1+rnd()*.7,0,-1.0-i*3.1))}
  sc.add(at(house(5,4,3,0xd99a8e),-1.8,0,-38)); sc.add(at(house(5,3.4,3,0x7fa7c9),3.4,0,-38));
  const D=new THREE.Group(), fur=plastic(C.dog,{roughness:.55,clearcoat:.25}), dk=plastic(C.dogDark,{roughness:.55,clearcoat:.25}); sc.add(D);
  const b=new THREE.Group(); D.add(b); b.add(at(box(.27,.25,.46,fur,.05),0,.29,-.12)); const tail=box(.07,.2,.07,fur,.03); at(tail,0,.46,-.36); tail.rotation.x=-.5; b.add(tail);
  const legs=[[-.085,.06],[.085,.06],[-.085,-.28],[.085,-.28]].map(p=>{const l=limb(.1,.19,.11,fur,null); at(l,p[0],.2,p[1]); b.add(l); return l});
  const hd=new THREE.Group(); at(hd,0,.43,.16); b.add(hd); hd.add(at(box(.36,.3,.3,fur,.06),0,.05,0)); hd.add(at(box(.24,.14,.14,plastic(0x93562f,{roughness:.55,clearcoat:.25}),.05),0,-.02,.18)); hd.add(at(box(.085,.055,.05,plastic(0x0c0c0d,{roughness:.15}),.022),0,.035,.255));
  const ears=[-1,1].map(s=>{const e=limb(.055,.24,.15,dk,null); at(e,s*.2,.17,-.01); hd.add(e); return e}); const fg=new THREE.Group(); fg.position.y=.1; hd.add(fg); face(fg,.36,.3,.3,{eyeY:.0,eyeX:.075,r:.019,mouth:9}); const bk=bucket(.86); at(bk,0,.155,0); bk.rotation.x=.04; hd.add(bk);
  shots.push({sc,fov:32,focus:3.55,lens:.034,cam:(t,c)=>{const z=.95*t; c.position.set(.12,.52,3.75+z); return V(.06,.60,z)},
    pose:t=>{const z=.95*t, w=t*2*Math.PI*2.1; D.position.set(0,0,z); D.rotation.y=.16; b.position.y=.022*Math.abs(Math.sin(w)); legs.forEach((l,i)=>l.rotation.x=.6*Math.sin(w+(i===0||i===3?0:Math.PI))); hd.rotation.set(.03*Math.sin(w*2),.05*Math.sin(w),.025*Math.sin(w)); ears.forEach((e,i)=>e.rotation.z=(i?1:-1)*(.1+.1*Math.abs(Math.sin(w+.6)))); tail.rotation.z=.5*Math.sin(w*2)}}) }
// ---- shot 4: except me ----
{ const sc=stage(V(-.8,.85,.75),{span:13,center:V(0,0,-6),sun:3.0}); paving(sc,-34,4,-23,23,2.1);
  const hs=[[0x8d9fd0,5,3.6],[0xd99a8e,4.4,3.2],[0x9bb58c,4.8,3.8],[0xc98b9b,5,3.4]]; let x=-10; hs.forEach(h=>{sc.add(at(house(h[1],h[2],3,h[0]),x+h[1]/2,0,-26)); x+=h[1]+.4}); for(let i=0;i<7;i++) sc.add(at(tree(3+rnd()*.7,1.2,i),-9+i*3.1+rnd(),0,-21-rnd()*2));
  const K=new THREE.Group(), g=plastic(0x187a30,{roughness:.5,clearcoat:.35}), gd=plastic(0x126126,{roughness:.55,clearcoat:.3}), skin=plastic(C.skin,{roughness:.5,clearcoat:.3}), hr=plastic(C.hair,{roughness:.28,clearcoat:.9}); sc.add(K);
  K.add(at(box(.44,.62,.27,g,.05),0,.91,0)); K.add(at(box(.3,.16,.04,gd,.02),0,.76,.135)); for(const s of[-1,1]){const a=limb(.13,.46,.17,g,box(.125,.13,.14,skin,.045)); at(a,s*.3,1.17,0); a.rotation.z=s*.09; K.add(a); const c=box(.012,.13,.012,plastic(0x0f0f10),.005); at(c,s*.05,1.075,.142); K.add(c)}
  const hood=new THREE.Mesh(new THREE.TorusGeometry(.165,.052,16,40),g); hood.scale.set(1.12,.92,.7); hood.rotation.x=Math.PI/2-.12; at(hood,0,1.215,.005); hood.castShadow=hood.receiveShadow=true; K.add(hood); const hb=box(.36,.2,.1,g,.05); at(hb,0,1.2,-.16); K.add(hb);
  const hd=new THREE.Group(); at(hd,0,1.23,0); K.add(hd); hd.add(at(box(.44,.42,.38,skin,.085),0,.21,0)); const fg=new THREE.Group(); fg.position.y=.21; hd.add(fg); face(fg,.44,.42,.38,{eyeY:.055,eyeX:.052,r:.0165,mouth:.098,mw:.1});
  hd.add(at(box(.475,.17,.42,hr,.08),0,.415,-.005)); hd.add(at(box(.47,.3,.12,hr,.05),0,.3,-.155)); for(const s of[-1,1]) hd.add(at(box(.045,.2,.2,hr,.02),s*.217,.315,-.02)); const f1=box(.462,.1,.06,hr,.03); at(f1,0,.375,.184); hd.add(f1); const f2=box(.2,.07,.055,hr,.027); at(f2,-.115,.335,.186); f2.rotation.z=.12; hd.add(f2);
  const P=[]; const add=(o,x0,v,z,ph)=>{const p=person(o); p.rotation.y=v>0?Math.PI/2:-Math.PI/2; sc.add(p); P.push({p,x0,v,z,ph})};
  // the walkers are timed so that somebody with a bucket is behind him on both sides until the last frame
  add({top:C.blue,legs:C.blue,coat:1},.95,.42,-2.4,0); add({top:C.maroon,legs:C.brown,coat:1},-1.5,.34,-4.2,1); add({top:C.red,legs:C.navy,dress:1,shortSleeve:1},3.4,-.62,-3.4,2); add({top:C.teal,legs:C.brown,coat:1},-3.4,.66,-3.0,.6); add({top:0x37404a,legs:C.navy},3.9,-.5,-6.2,1.4); add({top:C.blue,legs:C.navy},-3.8,.45,-7.5,2.2); add({top:C.green,legs:C.brown,coat:1},2.2,-.4,-9,.3); add({top:C.maroon,legs:C.brown},-1.0,-.4,-10,.9);
  shots.push({sc,fov:27,focus:2.55,lens:.026,cam:(t,c)=>{const k=ease(t/1.05); c.position.set(0,1.335,lerp(3.06,2.88,k)); return V(0,1.335,0)},
    pose:t=>{P.forEach(a=>{a.p.position.set(a.x0+a.v*t,0,a.z); a.p.userData.walk(a.ph+t*Math.abs(a.v)*8.2)}); hd.scale.y=1; K.position.y=.0025*Math.sin(t*2.6); const bl=[1.25,2.95].some(b=>Math.abs(t-b)<.07); fg.userData.eyes.forEach(e=>e.scale.y=bl?.12:1)}}) }

// ---- film-quality still per frame: average N renders over lens, shutter, sun disc and sky dome ----
const halton=(i,b)=>{let f=1,r=0;while(i>0){f/=b;r+=f*(i%b);i=Math.floor(i/b)}return r};
const S=[...Array(N)].map((_,i)=>{const h=[2,3,5,7,11,13].map(b=>halton(i+1,b)); const lr=Math.sqrt(h[2]),la=h[3]*6.28318, r=Math.sqrt(h[4]),a=h[5]*6.28318; return {ax:h[0]-.5,ay:h[1]-.5,lx:lr*Math.cos(la),ly:lr*Math.sin(la),dx:r*Math.cos(a),dz:r*Math.sin(a),dy:Math.sqrt(1-r*r*.96),tm:(i+.5)/N-.5,sx:h[3]-.5,sy:h[4]-.5}});
const opt={type:THREE.HalfFloatType,depthBuffer:true}; const rt=new THREE.WebGLRenderTarget(W,H,opt), acc=new THREE.WebGLRenderTarget(W,H,{type:THREE.FloatType,depthBuffer:false});
const qcam=new THREE.OrthographicCamera(-1,1,1,-1,0,1), quad=new THREE.Mesh(new THREE.PlaneGeometry(2,2)), qs=new THREE.Scene(); qs.add(quad);
const addM=new THREE.ShaderMaterial({uniforms:{t:{value:rt.texture},k:{value:1/N}},vertexShader:'varying vec2 u;void main(){u=uv;gl_Position=vec4(position.xy,0.,1.);}',fragmentShader:'uniform sampler2D t;uniform float k;varying vec2 u;void main(){gl_FragColor=vec4(min(texture2D(t,u).rgb,vec3(6.))*k,1.);}',blending:THREE.CustomBlending,blendSrc:THREE.OneFactor,blendDst:THREE.OneFactor,depthTest:false,depthWrite:false});
const outM=new THREE.ShaderMaterial({uniforms:{t:{value:acc.texture},e:{value:+(Q.get('e')||1.12)}},vertexShader:addM.vertexShader,fragmentShader:`uniform sampler2D t;uniform float e;varying vec2 u;
 float r(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);} void main(){vec3 c=texture2D(t,u).rgb*e; c=c/(1.+max(max(c.r,c.g),c.b)*.17); float l=dot(c,vec3(.2126,.7152,.0722)); c=max(vec3(0.),mix(vec3(l),c,1.2)); c=pow(c,vec3(1./2.2)); c=mix(c,c*c*(3.-2.*c),.35); vec2 q=u-.5; c*=1.-.16*dot(q,q)*2.; gl_FragColor=vec4(c+(r(gl_FragCoord.xy)-.5)/255.,1.);}`,depthTest:false,depthWrite:false});
const cam=new THREE.PerspectiveCamera(40,W/H,.1,300), cv=document.createElement('canvas'); cv.width=W; cv.height=H; const cx=cv.getContext('2d');
await document.fonts.load(`40px Cap`); await document.fonts.ready;
function frame(n){
  const T=n/FPS; let i=CUT.findLastIndex(c=>T>=c-.001), sh=shots[i], t=T-CUT[i], {sun,dome,sunDir,center}=sh.sc.userData;
  renderer.setRenderTarget(acc); renderer.setClearColor(0,0); renderer.clear(); renderer.autoClear=true;
  for(const s of S){ const tt=Math.max(0,t+s.tm*.5/FPS); sh.pose(tt); cam.fov=sh.fov; cam.updateProjectionMatrix(); const look=sh.cam(tt,cam); cam.lookAt(look); cam.updateMatrixWorld();
    const f=new THREE.Vector3(0,0,-sh.focus).applyMatrix4(cam.matrixWorld); const r=V(1,0,0).applyQuaternion(cam.quaternion), u=V(0,1,0).applyQuaternion(cam.quaternion);
    cam.position.addScaledVector(r,s.lx*sh.lens).addScaledVector(u,s.ly*sh.lens); cam.lookAt(f); cam.setViewOffset(W,H,s.ax,s.ay,W,H);
    sun.target.position.copy(center); sun.position.copy(center).addScaledVector(V(sunDir.x+s.sx*.05,sunDir.y,sunDir.z+s.sy*.05).normalize(),40);
    dome.target.position.copy(center); dome.position.copy(center).add(V(s.dx,Math.max(.12,s.dy),s.dz).multiplyScalar(40)); dome.intensity=(dome.userData.b??=dome.intensity);
    renderer.setRenderTarget(rt); renderer.autoClear=true; renderer.clear(); renderer.render(sh.sc,cam); quad.material=addM; renderer.autoClear=false; renderer.setRenderTarget(acc); renderer.render(qs,qcam); }
  renderer.setRenderTarget(null); renderer.autoClear=true; quad.material=outM; renderer.render(qs,qcam); cam.clearViewOffset();
  cx.drawImage(renderer.domElement,0,0);
  for(const [a,b,lines,y] of CAPS) if(T>=a-.001&&T<b-.001){const z=W*.054; cx.font=`${z}px Cap`; cx.textAlign='center'; cx.textBaseline='middle'; cx.lineJoin='round'; lines.forEach((l,j)=>{const yy=H*y+j*z*1.28; cx.strokeStyle='#0a0808'; cx.lineWidth=z*.2; cx.strokeText(l,W/2,yy); cx.fillStyle='#fff'; cx.fillText(l,W/2,yy)})}
}
const list=Q.get('f')?Q.get('f').split(',').map(Number):[...Array(FRAMES).keys()];
const t0=performance.now();
// sent as bytes, not as a Blob: Chrome keeps every Blob until it collects garbage, and stops sending them past 500 MiB
const png=()=>Uint8Array.from(atob(cv.toDataURL('image/png').split(',')[1]),c=>c.charCodeAt(0));
for(const n of list){frame(n); await fetch(`/f${String(n).padStart(4,'0')}.png`,{method:'POST',body:png()})}
await log(`${list.length} frames ${(performance.now()-t0).toFixed(0)} ms  GPU ${renderer.getContext().getParameter(renderer.getContext().RENDERER)}`);
await fetch('/done',{method:'POST'});
