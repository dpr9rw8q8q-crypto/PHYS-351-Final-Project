// Rendering-cache regressions; no browser or hardware is started.
const {readFileSync}=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=readFileSync('JScratch/js/ui.js','utf8').split('for(const key of UI_VISUAL_FIELDS)')[0];
const context=vm.createContext({console});
vm.runInContext(`
let resolutions=0,score=1;
const ENGINE={baseUnitScale:1,frameNumber:0};
class Sprite { constructor(name){this.name=name;this.scale=1;} setScale(n){this.scale=n;} }
const document={createElement:()=>({width:1,height:1,getContext:()=>({measureText:t=>({width:t.length*8})})})};
const imageMedia=new WeakMap();
const createScriptContext=()=>({});
const resolveValue=v=>{resolutions++;return v&&v.type==='score'?score:v;};
const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
const mediaBoolean=Boolean;
const setSpriteCoordinateMode=()=>{};
const reportRuntimeError=e=>{throw e;};
${source}
const label=new UISprite('label');
label.applyDefinition('text',{text:'Water',size:20},{});
const initial=label._uiSnapshot;
for(let i=0;i<100;i++)label.prepareFrame();
if(label._uiSnapshot!==initial)throw Error('Static label was recomputed');
label.setUIProperty('text','Syrup 1');
if(label._uiSnapshot.values.text!=='Syrup 1')throw Error('Text change was lost');
label.setUIProperty('text',{type:'score'});
score=2;label.prepareFrame();
if(label._uiSnapshot.values.text!==2)throw Error('Live reporter stopped updating');
label.applyDefinition('circle',{radius:2},{});
if(label._uiSnapshot.width!==4)throw Error('New definition used old layout');
label.width=10;label.prepareFrame();
if(label._uiSnapshot.width!==10)throw Error('Width update was lost');
`,context);
console.log('PASS: static UI caching, changed labels, live bindings, redefinition, sizing');
const engineSource=readFileSync('JScratch/js/back-process.js','utf8');
const gameLoop=engineSource.slice(engineSource.indexOf('function gameLoop(timestamp){'),engineSource.indexOf('/* EVENTS */',engineSource.indexOf('function gameLoop(timestamp){')));
for (const fps of [30,60]) {
const loopContext=vm.createContext({performance,requestAnimationFrame:()=>1,requestRuntimeFrame:()=>1});
vm.runInContext(`
const canvas={dataset:{targetFps:'${fps}'}};
const ENGINE={running:true,paused:false,lastTime:0,clock:0,animationClock:0,frameNumber:0,waiters:new Set(),lastRender:0,frameInterval:1000/60};
let renders=0;
const render=()=>renders++;
${gameLoop}
gameLoop(100);gameLoop(116);gameLoop(133.34);gameLoop(150);gameLoop(166.68);
if(ENGINE.frameNumber!==${fps===60?5:3}||renders!==${fps===60?5:3})throw Error('Pi frame limiter failed');
if(Math.abs(ENGINE.clock-66.68)>0.01)throw Error('Limiter lost elapsed animation time');
`,loopContext);
}
console.log('PASS: 30/60 FPS simulation and rendering preserve elapsed time');

const schedule=engineSource.slice(engineSource.indexOf('function requestRuntimeFrame('),engineSource.indexOf('const clamp='));
for (const fps of [30,60]) {
vm.runInNewContext(`
const canvas={dataset:{targetFps:'${fps}'}};
let timerCalls=0,rafCalls=0,received=0;
const performance={now:()=>123};
const setTimeout=(callback,delay)=>{timerCalls++;if(Math.abs(delay-1000/${fps})>0.01)throw Error('Unbounded timer');callback();return 5;};
const requestAnimationFrame=()=>{rafCalls++;return 7;};
${schedule}
if(requestRuntimeFrame(time=>received=time)!==5||received!==123||timerCalls!==1||rafCalls!==0)throw Error('Pi still waits on vsync');
canvas.dataset={};
if(requestRuntimeFrame(()=>{})!==7||rafCalls!==1)throw Error('Desktop no longer uses vsync');
`);
}
console.log('PASS: Pi uses a bounded timer independently of vsync; desktop retains RAF');
