const $ = id => document.getElementById(id);
const clamp = (v,min=0,max=1)=>Math.max(min,Math.min(max,v));
const smooth = (a,b,v)=>{const t=clamp((v-a)/(b-a));return t*t*(3-2*t)};
const films=[
  {id:'film',name:'AXENQO Studios',role:'ORIGINAL MOTION FILM',title:'Ideas into outcomes.',desc:'A cinematic journey from the first brief to the finished result. Three scenes. One clear intention.',film:true,duration:'0:24',seconds:24,src:'/studios/axenqo-ideas-into-outcomes-veo.mp4',poster:'/studios/axenqo-film-poster-veo.jpg'},
  {id:'intelligence',name:'AXENQO Studios',role:'ORIGINAL MOTION FILM',title:'The intelligence.',desc:'From a single brief to a precise result. A study in how intelligence transforms an idea into something tangible.',film:true,duration:'1:00',seconds:60,src:'/studios/axenqo-the-intelligence.mp4',poster:'/studios/axenqo-the-intelligence-poster.jpg'},
  {id:'future',name:'AXENQO Studios',role:'ORIGINAL MOTION FILM',title:'The future of work.',desc:'Human judgment meets AI capability. A new way to move from a shared intention to a finished result.',film:true,duration:'1:00',seconds:60,src:'/studios/axenqo-the-future-of-work-revised.mp4',poster:'/studios/axenqo-the-future-of-work-revised-poster.jpg'},
  {id:'trust',name:'AXENQO Studios',role:'ORIGINAL MOTION FILM',title:'The trust layer.',desc:'Intelligence works. Trust connects. A quiet visual study of the connections that turn individual effort into shared progress.',film:true,duration:'0:20',seconds:20,src:'/studios/axenqo-the-trust-layer.mp4',poster:'/studios/axenqo-the-trust-layer-poster.jpg'}
];
const journey=$('journey'),canvas=$('emblem'),cinema=$('cinema'),opening=$('opening'),screens=$('screens'),portal=document.querySelector('.portal'),ambient=document.querySelector('.ambient'),floor=document.querySelector('.floor'),reduced=matchMedia('(prefers-reduced-motion: reduce)');
screens.innerHTML=films.map((a,i)=>`<article class="screen screen-film"><div class="movie-frame"><video muted playsinline loop preload="none" poster="${a.poster}" data-src="${a.src}"></video><div class="movie-hud"><span><i></i> ORIGINAL MOTION FILM</span><span>${a.seconds} SEC / ${String(i+1).padStart(2,'0')}</span></div><div class="movie-foot">AXENQO STUDIOS <span>${String(i+1).padStart(2,'0')} / ORIGINAL FILM</span></div></div></article>`).join('');
$('classicCards').innerHTML=films.map((a,i)=>`<article class="classic-card classic-film"><img src="${a.poster}" alt="${a.title}" loading="lazy"><div><p class="micro">${String(i+1).padStart(2,'0')} / ORIGINAL MOTION FILM / ${a.duration}</p><h3>${a.title}</h3><p>${a.desc}</p><button class="primary" type="button" data-film="${i}">Play film &#9654;</button></div></article>`).join('');
const cards=[...screens.children],previews=[...screens.querySelectorAll('video')];
const filmDialog=$('filmDialog'), fullFilm=$('fullFilm'), feature=$('feature');
let active=-1,classic=false,current=0,target=0,chapter=0,raf=0,visible=!document.hidden,lastFrame=0;
let pointerX=0,pointerY=0,previewWanted=-1,soundEnabled=false,audio=null,master=null,bed=null,noise=null;
let lastWheel=0,wheelSum=0,wheelUsed=false,gestureLock=0,touch=null,lastMaster=-1,lastBed=-1;
const introEnd=.27,outroEnd=1.28,finalChapter=films.length+1;
const outro=$('screeningOutro');
const positionFor=n=>n===0?0:n===finalChapter?outroEnd:introEnd+((n-1)/(films.length-1))*(1-introEnd);
function preload(i){
  const v=previews[i];if(!v||v.getAttribute('src'))return;
  v.src=v.dataset.src;v.preload='metadata';
}
function syncPreview(next){
  if(next===previewWanted)return;
  previewWanted=next;
  if(next>=0){
    preload(next);const v=previews[next];v.volume=0;v.muted=!soundEnabled;
    v.play().catch(()=>{v.muted=true;v.play().catch(()=>{})});
    preload(next+1);preload(next-1);
  }
}
function fadePreviews(dt){
  const mix=1-Math.exp(-dt/115);
  previews.forEach((v,i)=>{
    const selected=i===previewWanted&&visible&&!filmDialog.open&&!classic;
    const vol=selected&&soundEnabled?.66:0;
    if(selected&&soundEnabled&&v.muted)v.muted=false;
    v.volume=clamp(v.volume+(vol-v.volume)*mix);
    if(Math.abs(v.volume-vol)<.004)v.volume=vol;
    if(!selected&&v.volume<.008){v.pause();v.muted=true;}
    if(selected&&!soundEnabled)v.muted=true;
  });
}
function pausePreviews(){
  previewWanted=-1;previews.forEach(v=>{v.pause();v.muted=true;v.volume=0});
}
function updateBed(){
  if(!audio||!master||!bed)return;
  const allowed=soundEnabled&&visible&&!classic&&!filmDialog.open;
  const m=allowed?1:0,b=previewWanted>=0?.20:.65;
  if(m!==lastMaster){master.gain.setTargetAtTime(m,audio.currentTime,.09);lastMaster=m;}
  if(b!==lastBed){bed.gain.setTargetAtTime(b,audio.currentTime,.35);lastBed=b;}
}
function setupAudio(){
  if(audio)return;
  const AC=window.AudioContext||window.webkitAudioContext;if(!AC)return;
  audio=new AC();
  master=audio.createGain();master.gain.value=0;
  const limiter=audio.createDynamicsCompressor();limiter.threshold.value=-18;limiter.ratio.value=4;master.connect(limiter).connect(audio.destination);
  bed=audio.createGain();bed.gain.value=.25;bed.connect(master);
  const filter=audio.createBiquadFilter();filter.type='lowpass';filter.frequency.value=540;filter.Q.value=.6;filter.connect(bed);
  [55,82.41,110,164.81,220].forEach((freq,i)=>{
    const o=audio.createOscillator(),g=audio.createGain(),lfo=audio.createOscillator(),depth=audio.createGain();
    o.type=i<2?'sine':'triangle';o.frequency.value=freq;g.gain.value=.018/(1+i*.56);
    lfo.frequency.value=.065+i*.023;depth.gain.value=g.gain.value*.23;lfo.connect(depth).connect(g.gain);o.connect(g).connect(filter);o.start();lfo.start();
  });
  noise=audio.createBuffer(1,Math.ceil(audio.sampleRate*1.1),audio.sampleRate);
  const data=noise.getChannelData(0);let last=0;for(let i=0;i<data.length;i++){last=.82*last+.18*(Math.random()*2-1);data[i]=last;}
}
async function setSound(on){
  soundEnabled=on;$('sound').setAttribute('aria-pressed',String(on));$('sound').textContent=on?'Sound: On':'Sound: Off';
  if(on){
    try{setupAudio();if(audio)await audio.resume()}catch{}
    if(previewWanted>=0){const v=previews[previewWanted];v.muted=false;v.play().catch(()=>{v.muted=true;v.play().catch(()=>{})});}
  }else{previews.forEach(v=>{v.muted=true;v.volume=0});}
  updateBed();
}
function transitionSound(from,to){
  if(!audio||!master||!noise||!soundEnabled||audio.state!=='running'||!visible||filmDialog.open)return;
  const now=audio.currentTime, dur=.68;
  const source=audio.createBufferSource(),filter=audio.createBiquadFilter(),env=audio.createGain();
  source.buffer=noise;filter.type='bandpass';filter.Q.value=.7;filter.frequency.setValueAtTime(180,now);filter.frequency.exponentialRampToValueAtTime(820,now+.24);filter.frequency.exponentialRampToValueAtTime(120,now+dur);
  env.gain.setValueAtTime(.0001,now);env.gain.exponentialRampToValueAtTime(.105,now+.16);env.gain.exponentialRampToValueAtTime(.0001,now+dur);
  source.connect(filter).connect(env).connect(master);source.start(now);source.stop(now+dur);
  const tone=audio.createOscillator(),g=audio.createGain(),base=to>from?146.83:110;
  tone.type='sine';tone.frequency.setValueAtTime(base,now+.18);tone.frequency.exponentialRampToValueAtTime(base*1.5,now+.56);
  g.gain.setValueAtTime(.0001,now);g.gain.exponentialRampToValueAtTime(.045,now+.25);g.gain.exponentialRampToValueAtTime(.0001,now+.9);
  tone.connect(g).connect(master);tone.start(now);tone.stop(now+.92);
}
function openFilm(a){
  pausePreviews();fullFilm.src=a.src;fullFilm.poster=a.poster;$('filmDialogTitle').textContent='AXENQO STUDIOS / '+a.title.toUpperCase();$('filmDialogCaption').textContent='Original AXENQO brand film / '+a.seconds+' seconds';
  filmDialog.setAttribute('aria-label','Play '+a.title);filmDialog.showModal();updateBed();fullFilm.muted=false;fullFilm.volume=1;fullFilm.currentTime=0;fullFilm.play().catch(()=>{});
}
filmDialog.addEventListener('close',()=>{fullFilm.pause();previewWanted=-1;updateBed();});
$('closeFilm').onclick=()=>filmDialog.close();
function renderActive(i,animate=true){
  if(i===active)return; active=i;const a=films[i];
  $('category').textContent='ORIGINAL MOTION FILM / '+a.duration+' / 2026';
  feature.classList.toggle('is-film',true);$('details').textContent='Play film';
  $('filmTitle').textContent=a.title;$('filmDescription').textContent=a.desc;$('count').textContent=String(i+1).padStart(2,'0')+' / '+String(films.length).padStart(2,'0');
  document.querySelector('.chapter-hint').textContent=i===films.length-1?'SCROLL TO EXIT SCREENING':'SCROLL TO EXPLORE / ↕';
  $('previous').setAttribute('aria-label',i===0?'Return to opening':'Previous film');$('previous').disabled=false;$('next').disabled=false;$('next').setAttribute('aria-label',i===films.length-1?'Exit screening':'Next film');
  if(animate&&!reduced.matches&&feature.animate){
    feature.getAnimations().forEach(a=>a.cancel());feature.animate([{opacity:.23,transform:'translateY(10px)'},{opacity:1,transform:'translateY(0)'}],{duration:560,easing:'cubic-bezier(.22,.61,.36,1)'});
  }
}
function go(n){
  n=clamp(n,0,finalChapter);if(n===chapter)return;
  transitionSound(chapter,n);chapter=n;target=positionFor(n);
  if(n>0&&n<=films.length)preload(n-1);
  if(n===0)previewWanted=-1;
  gestureLock=performance.now()+680;
}
$('enter').onclick=()=>go(1);
$('returnFilms').onclick=()=>go(films.length);
$('sound').onclick=()=>setSound(!soundEnabled);
$('previous').onclick=()=>go(chapter-1);
$('next').onclick=()=>go(chapter+1);
$('back').onclick=()=>window.scrollTo({top:0,behavior:'smooth'});
$('details').onclick=()=>openFilm(films[Math.max(0,active)]);
$('classicCards').addEventListener('click',e=>{const b=e.target.closest('[data-film]');if(b)openFilm(films[+b.dataset.film])});
window.addEventListener('wheel',e=>{
  if(classic||filmDialog.open||e.ctrlKey)return;
  e.preventDefault();const now=performance.now();
  if(now-lastWheel>150){wheelSum=0;wheelUsed=false;}lastWheel=now;
  if(wheelUsed||now<gestureLock){wheelUsed=true;return;}
  const delta=(Math.abs(e.deltaY)>=Math.abs(e.deltaX)?e.deltaY:e.deltaX)*(e.deltaMode===1?16:e.deltaMode===2?innerHeight:1);
  if(Math.sign(delta)!==Math.sign(wheelSum))wheelSum=0;wheelSum+=delta;
  if(Math.abs(wheelSum)>=28){wheelUsed=true;go(chapter+Math.sign(wheelSum));}
},{passive:false});
journey.addEventListener('touchstart',e=>{if(!classic&&!filmDialog.open&&e.touches.length===1)touch={x:e.touches[0].clientX,y:e.touches[0].clientY};else touch=null;},{passive:true});
journey.addEventListener('touchend',e=>{if(!touch||!e.changedTouches.length)return;const p=e.changedTouches[0],dy=touch.y-p.clientY,dx=touch.x-p.clientX;touch=null;const delta=Math.abs(dy)>Math.abs(dx)?dy:dx;if(Math.abs(delta)>48&&performance.now()>gestureLock)go(chapter+Math.sign(delta));},{passive:true});
journey.addEventListener('touchcancel',()=>touch=null,{passive:true});
window.addEventListener('keydown',e=>{
  if(classic||filmDialog.open||e.ctrlKey||e.altKey||e.metaKey||e.target.closest('input,textarea,select'))return;
  const map={ArrowDown:1,ArrowRight:1,PageDown:1,ArrowUp:-1,ArrowLeft:-1,PageUp:-1};
  if(e.key in map){e.preventDefault();if(!e.repeat)go(chapter+map[e.key]);}
  else if(e.key==='Home'||e.key==='End'){e.preventDefault();go(e.key==='Home'?0:finalChapter);}
});
window.addEventListener('pointermove',e=>{pointerX=(e.clientX/innerWidth-.5)*2;pointerY=(e.clientY/innerHeight-.5)*2},{passive:true});
document.addEventListener('visibilitychange',()=>{
  visible=!document.hidden;
  if(!visible){pausePreviews();if(filmDialog.open)fullFilm.pause();if(audio)audio.suspend().catch(()=>{});}
  else{if(audio&&soundEnabled)audio.resume().catch(()=>{});lastFrame=0;if(!classic&&!raf)raf=requestAnimationFrame(draw);}updateBed();
});
function classicMode(on){
  classic=on;document.body.classList.toggle('classic-mode',on);document.body.classList.toggle('cinematic-mode',!on);
  $('view').textContent=on?'Cinematic view':'Classic view';$('view').setAttribute('aria-pressed',String(on));pausePreviews();updateBed();
  if(on){if(raf)cancelAnimationFrame(raf);raf=0;window.scrollTo(0,0);}
  else{window.scrollTo(0,0);chapter=0;current=target=0;lastFrame=0;gestureLock=0;wheelUsed=false;wheelSum=0;if(!raf)raf=requestAnimationFrame(draw);}
}
$('view').onclick=()=>{if(renderer)classicMode(!classic);};document.querySelector('.skip').onclick=e=>{e.preventDefault();classicMode(true);$('classicTitle').focus({preventScroll:true});};
reduced.addEventListener('change',e=>{if(e.matches)classicMode(true)});
function createRenderer(){
  const gl=canvas.getContext('webgl',{alpha:true,antialias:true,premultipliedAlpha:false,depth:true,preserveDrawingBuffer:false});if(!gl)return null;
  const vs=`
  attribute vec3 aPos;attribute vec3 aNormal;attribute float aFace;
  uniform vec3 uRot;uniform float uCam,uAspect,uShift,uScale;varying vec3 vPos,vNormal,vWorld;varying float vFace;
  vec3 turn(vec3 p,vec3 r){float c=cos(r.x),s=sin(r.x);p=vec3(p.x,c*p.y-s*p.z,s*p.y+c*p.z);c=cos(r.y);s=sin(r.y);p=vec3(c*p.x+s*p.z,p.y,-s*p.x+c*p.z);c=cos(r.z);s=sin(r.z);return vec3(c*p.x-s*p.y,s*p.x+c*p.y,p.z);}
  void main(){vec3 p=turn(aPos*uScale,uRot);vPos=aPos;vWorld=p;vNormal=turn(aNormal,uRot);vFace=aFace;float d=uCam-p.z;float f=2.55;float near=.08,far=30.;gl_Position=vec4(p.x*f/uAspect,(p.y+uShift)*f,((far+near)/(far-near))*d-2.*far*near/(far-near),d);}
  `;
  const fs=`
  precision mediump float;varying vec3 vPos,vNormal,vWorld;varying float vFace;uniform float uTime,uEnter;
  float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
  void main(){vec3 n=normalize(vNormal);vec3 v=normalize(vec3(0.,.2,5.)-vWorld);vec3 l=normalize(vec3(-.55+sin(uTime*.27)*.33,.8,.75));vec3 h=normalize(l+v);float diffuse=max(dot(n,l),0.);float spec=pow(max(dot(n,h),0.),35.);float fresnel=pow(1.-max(dot(n,v),0.),3.);float brush=sin((vPos.x+vPos.y*.33)*235.)*.007+hash(vPos.xy*vec2(230.,310.))*.018;vec3 base=mix(vec3(.028,.043,.037),vec3(.15,.20,.17),smoothstep(-1.,1.,vPos.y));vec3 col=base*(.60+diffuse*1.4)+brush;float rim=pow(max(dot(n,normalize(vec3(.75,-.18,.5))),0.),12.);col+=vec3(.88,.94,.90)*spec*.78+vec3(.22,.38,.30)*fresnel*.42+vec3(.63,.70,.63)*rim*.22;
  float sweep=exp(-pow((vPos.x-vPos.y*.38-sin(uTime*.25)*1.6)*2.8,2.));col+=vec3(.28,.43,.34)*sweep*.16;
  if(vFace>.5){col+=vec3(.34,.41,.36)*(.24+diffuse*.38+spec*.36);}
  col+=uEnter*vec3(.11,.19,.10)*.35;gl_FragColor=vec4(col,1.);}
  `;
  function shader(type,source){const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){gl.deleteShader(s);return null}return s}
  const v=shader(gl.VERTEX_SHADER,vs),f=shader(gl.FRAGMENT_SHADER,fs);if(!v||!f)return null;const program=gl.createProgram();gl.attachShader(program,v);gl.attachShader(program,f);gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))return null;gl.useProgram(program);gl.deleteShader(v);gl.deleteShader(f);
  const data=[];const sub=(a,b)=>a.map((v,i)=>v-b[i]);const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];const unit=v=>{const n=Math.hypot(...v)||1;return v.map(x=>x/n)};const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
  function tri(a,b,c,n,face){const normal=n||unit(cross(sub(b,a),sub(c,a)));for(const p of [a,b,c])data.push(...p,...normal,face)}
  // The two strokes of mark-dark.svg (viewBox 365 x 255), clockwise and convex.
  const shapes=[[[143,0],[226,0],[223,22],[222,28.5],[219,35],[100,255],[0,255]],[[215,68],[265,68],[279,80],[365,255],[245,255],[180,133]]];
  // Moves every edge inward by the same distance, so the bevel is even on long and short sides alike.
  const insetBy=(pts,d)=>pts.map((p,i)=>{const n=pts.length,a=pts[(i+n-1)%n],b=pts[(i+1)%n],e=(u,v)=>{const l=Math.hypot(v[0]-u[0],v[1]-u[1]);return[-(v[1]-u[1])/l,(v[0]-u[0])/l]},m=e(a,p),k=e(p,b),q=d/(1+m[0]*k[0]+m[1]*k[1]);return[p[0]+(m[0]+k[0])*q,p[1]+(m[1]+k[1])*q]});
  const place=([x,y])=>[(x-182.5)/134,(127.5-y)/134+.06];
  for(const raw of shapes){const pts=raw.map(place);const cx=pts.reduce((s,p)=>s+p[0],0)/pts.length,cy=pts.reduce((s,p)=>s+p[1],0)/pts.length;
    const inset=insetBy(raw,10).map(place);const front=inset.map(([x,y])=>[x,y,.185]),back=inset.map(([x,y])=>[x,y,-.185]),outerF=pts.map(([x,y])=>[x,y,.112]),outerB=pts.map(([x,y])=>[x,y,-.112]);
    for(let j=1;j<pts.length-1;j++){tri(front[0],front[j],front[j+1],[0,0,1],0);tri(back[0],back[j+1],back[j],[0,0,-1],0)}
    function quad(a,b,c,d,center,face){let n=unit(cross(sub(b,a),sub(c,a)));const mid=a.map((x,i)=>(x+b[i]+c[i]+d[i])/4);if(dot(n,sub(mid,center))<0)n=n.map(x=>-x);tri(a,b,c,n,face);tri(a,c,d,n,face)}
    for(let i=0;i<pts.length;i++){const j=(i+1)%pts.length;quad(outerF[i],outerF[j],outerB[j],outerB[i],[cx,cy,0],.4);quad(front[i],front[j],outerF[j],outerF[i],[cx,cy,0],1);quad(outerB[i],outerB[j],back[j],back[i],[cx,cy,0],1)}
  }
  const buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(data),gl.STATIC_DRAW);
  for(const [name,size,offset] of [['aPos',3,0],['aNormal',3,12],['aFace',1,24]]){const loc=gl.getAttribLocation(program,name);gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,size,gl.FLOAT,false,28,offset)}
  const U={};for(const n of ['uRot','uCam','uAspect','uShift','uScale','uTime','uEnter'])U[n]=gl.getUniformLocation(program,n);
  gl.enable(gl.DEPTH_TEST);gl.clearColor(0,0,0,0);let width=0,height=0;
  return {render(t,p){const ratio=Math.min(devicePixelRatio||1,1.65),w=Math.round(canvas.clientWidth*ratio),h=Math.round(canvas.clientHeight*ratio);if(w!==width||h!==height){width=w;height=h;canvas.width=w;canvas.height=h;gl.viewport(0,0,w,h)}if(!w||!h)return;
    const q=smooth(0,.94,p), cam=5.45-4.47*q, scale=.89*clamp(w/h,.52,1);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.uniform3f(U.uRot,-.08+pointerY*.06+.23*q,.11+Math.sin(t*.00035)*.09+pointerX*.10+.35*q,-.018+.71*q);gl.uniform1f(U.uCam,cam);gl.uniform1f(U.uAspect,w/h);gl.uniform1f(U.uShift,.55*(1-q));gl.uniform1f(U.uScale,scale);gl.uniform1f(U.uTime,t*.001);gl.uniform1f(U.uEnter,q);gl.drawArrays(gl.TRIANGLES,0,data.length/7);}}}
let renderer=null;
try{renderer=createRenderer()}catch(e){console.warn('AXENQO cinematic fallback:',e.message)}
canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();renderer=null;classicMode(true);$('view').disabled=true;$('view').textContent='Classic view active'});
function draw(t){
  raf=0;if(classic||!visible)return;
  const dt=lastFrame?clamp(t-lastFrame,8,65):16.7;lastFrame=t;
  current+=(target-current)*(1-Math.exp(-dt/160));if(Math.abs(target-current)<.0003)current=target;
  const p=clamp(current/introEnd),q=clamp((current-1)/(outroEnd-1)),outroReveal=smooth(.34,.95,q),logoFade=Math.max(1-smooth(.58,.94,p),smooth(.28,.92,q)),textFade=1-smooth(.03,.38,p),flash=Math.max(smooth(.42,.69,p)*(1-smooth(.72,1,p)),smooth(.08,.35,q)*(1-smooth(.48,.92,q))*.65);
  canvas.style.opacity=String(logoFade);opening.style.opacity=String(textFade);opening.style.transform=`translateY(${-p*36}px)`;opening.inert=textFade<.5;
  portal.style.opacity=String(flash*.50);portal.style.transform=`scale(${.45+p*1.8-q*1.3})`;ambient.style.opacity=String(.88-.53*smooth(.35,1,p)+.49*outroReveal);floor.style.opacity=String(.58-.28*smooth(.42,1,p)+.22*outroReveal);
  const visibleGallery=smooth(.60,1,p)*(1-smooth(.04,.82,q)),galleryActive=visibleGallery>.75;cinema.style.opacity=String(visibleGallery);cinema.classList.toggle('active',galleryActive);cinema.inert=!galleryActive;
  outro.style.opacity=String(outroReveal);outro.style.transform=`translateY(${(1-outroReveal)*26}px)`;outro.inert=outroReveal<.82;
  const g=clamp((current-introEnd)/(1-introEnd))*(films.length-1)+q*1.2,i=clamp(Math.round(g),0,films.length-1);
  renderActive(i,galleryActive);
  syncPreview(galleryActive&&visible&&!filmDialog.open&&q<.08&&Math.abs(g-i)<.38?i:-1);fadePreviews(dt);updateBed();
  const mobile=innerWidth<850;cards.forEach((card,j)=>{
    const d=j-g,abs=Math.abs(d),spacing=mobile?innerWidth*.96:innerWidth*.625,x=d*spacing,z=-Math.min(abs,3)*330-235*(1-visibleGallery),y=22*(1-visibleGallery),angle=clamp(-d*30,-46,46);
    card.style.transform=`translate3d(calc(-50% + ${x}px),calc(-50% + ${y}px),${z}px) rotateY(${angle}deg)`;
    card.style.opacity=String(clamp(1-abs*.61)*visibleGallery);card.style.zIndex=String(100-Math.round(abs*30));
    card.style.filter=`brightness(${1-Math.min(abs,1)*.28})`;
  });
  $('progress').style.transform=`scaleX(${current/outroEnd})`;if(logoFade>.002&&renderer)renderer.render(t,q>0?1-q:p);
  raf=requestAnimationFrame(draw);
}
renderActive(0,false);
if(!renderer||reduced.matches){classicMode(true);if(!renderer){$('view').disabled=true;$('view').textContent='Classic view active';}}else{classicMode(false)}
