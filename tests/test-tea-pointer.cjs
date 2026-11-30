const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const root=require('node:path').resolve(__dirname,'../JScratch');
for(const fallback of [false,true]){
 const listeners={}; const target=name=>({addEventListener(type,fn){(listeners[name+type]??=[]).push(fn)},setPointerCapture(){}});
 let frame;const state={window:target('w'),canvas:target('c'),ENGINE:{variables:{'Gesture done':true}},SENSING:{keys:{}},requestAnimationFrame(fn){frame=fn},getMousePosition(p){state.position=p}};
 if(!fallback)state.window.PointerEvent=function(){};
 vm.runInNewContext(fs.readFileSync(root+'/js/tea-pointer.js','utf8'),state);
 const emit=(type,data)=>{for(const fn of listeners[type]??[])fn({cancelable:true,preventDefault(){},stopImmediatePropagation(){},...data})};
 const down={isPrimary:true,button:0,pointerId:7,clientX:120,clientY:100},up={...down,clientX:40};
 const send=(cancel=false)=>fallback?(emit('ctouchstart',{changedTouches:[{identifier:7,...down}]}),emit(cancel?'wtouchcancel':'wtouchend',{changedTouches:[{identifier:7,...up}]})):(emit('cpointerdown',down),emit(cancel?'wpointercancel':'wpointerup',up));
 send();frame();assert.equal(state.SENSING.keys.leftclick,true);assert.equal(state.position.clientX,120);
 frame();assert.equal(state.SENSING.keys.leftclick,true,'must retain fast tap until target recorded');
 state.ENGINE.variables['Press recorded']=true;frame();assert.equal(state.SENSING.keys.leftclick,false);assert.equal(state.position.clientX,40);
 state.ENGINE.variables['Gesture done']=true;frame();send(true);frame();assert.equal(state.SENSING.keys.leftclick,false,'cancel must not activate');
 console.log(fallback?'Touch-event fallback passed':'Touch pointer events passed');
}
