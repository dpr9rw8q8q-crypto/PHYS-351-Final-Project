// Progress transport supplies live leveling variables to the JScratch scene.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const vars={'Menu ready':true,'Progress active':true};
let state={section:'progress',stage:'leveling',message:'Teamaker is not leveled',percent:40,busy:true,customer_id:1,
    leveling:{x:.2,y:-.03,z:1.001,leveled:false,elapsed_seconds:1.2,required_seconds:3}};
const context=vm.createContext({ENGINE:{variables:vars},requestRuntimeFrame:()=>{},setTimeout:()=>{},
    broadcastMessage:()=>{},fetch:async()=>({ok:true,json:async()=>state})});
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
    vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../JScratch/js/tea-order.js'),'utf8'),context);
    await flush();
    assert.equal(vars['Level active'],true);
    assert.equal(vars['Level status'],'Teamaker is not leveled');
    assert.equal(vars['Level x'],'X: +0.200 g');
    assert.equal(vars['Level y'],'Y: -0.030 g');
    assert.equal(vars['Level z'],'Z: +1.001 g');
    assert.equal(vars['Progress artwork'],'queued'); // No missing leveling.svg request.
    assert.equal(vars['Progress message'],'Checking level: 1.2 / 3.0 s');
    state.leveling={...state.leveling,x:0,leveled:true,elapsed_seconds:3};
    await vm.runInContext('pollTeaProgress()',context);
    assert.equal(vars['Level status'],'Teamaker is Leveled');
    state={...state,stage:'queued',message:'Press the flashing RGB button',leveling:null};
    await vm.runInContext('pollTeaProgress()',context);
    assert.equal(vars['Level active'],false);
    assert.equal(vars['Progress message'],'Press the flashing RGB button');
    assert.equal(vars['Progress heading text'],'A little magic in the making');
    const events=[];
    const directVars={'Idle ready':true,'Menu ready':false,'Progress active':false};
    state={...state,section:'complete',stage:'complete',busy:false,message:'Test complete',leveling:null};
    const direct=vm.createContext({ENGINE:{variables:directVars},location:{search:'?website-test=1'},
        requestRuntimeFrame:()=>{},setTimeout:()=>{},broadcastMessage:name=>events.push(name),
        fetch:async()=>({ok:true,json:async()=>state})});
    vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../JScratch/js/tea-order.js'),'utf8'),direct);
    await flush();
    assert(events.includes('Show test progress'));
    assert.equal(directVars['Progress active'],true);
    console.log('Leveling bridge: live values, status, timing, and confirmation transition passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
