'use strict';
const $ = id => document.getElementById(id);
const catalog = {
    valve:{title:'Solenoid valve',sub:'Water · syrup 1/2 · sugar'},
    dc:{title:'DC motor',sub:'PWM speed and timed run'},
    stepper:{title:'Stepper motor',sub:'Four coils + sleep'},
    distance:{title:'Ultrasonic sensor',sub:'HC-SR04 live distance'},
    rgb:{title:'RGB light / button',sub:'Color + switch input'},
    acceleration:{title:'Accelerometer',sub:'LIS3DH live X / Y / Z'},
    io:{title:'GPIO / AW9523',sub:'Digital output or input'}
};
const defaults=window.componentTestDefaults;
const labels={pin:'Control pin',a1:'Coil A1',a2:'Coil A2',b1:'Coil B1',b2:'Coil B2',sleep:'Sleep / enable',trig:'Trigger',echo:'Echo',red:'Red',green:'Green',blue:'Blue',button:'Button',seconds:'Test seconds (0.1–99)',duty:'Duty % (0–100)',frequency:'PWM Hz (1–1000)',steps:'Steps (1–1000)'};
let choice=null, config={}, running=false, pending=false, latest='', edit=null, value='', fresh=true, uiError=false, prepared=false, requestVersion=0;
function escapeText(value){return String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
for(const [key,item] of Object.entries(catalog)){
    const button=document.createElement('button');
    button.innerHTML=escapeText(item.title)+'<small>'+escapeText(item.sub)+'</small>';
    button.onclick=()=>select(key);
    $('menu').append(button);
}
function select(key){
    if(running||pending)return;
    choice=key;
    config=JSON.parse(JSON.stringify(defaults[key]));
    $('menu').hidden=true; $('settings').hidden=false; $('back').hidden=false;
    $('title').textContent=catalog[key].title; $('start').disabled=false;
    $('status').textContent='Setting selected outputs inactive…'; render();
}
function numeric(name,current,pin=false){
    const assignment=pin?config.pins[name]:null;
    const expander=assignment?.type==='expander';
    const source=pin&&choice!=='distance'?`<div class="row pin-source" role="group" aria-label="${labels[name]} board">${[['gpio','Pi GPIO'],['expander','Expander']].map(([type,title])=>`<button type="button" class="source ${assignment.type===type?'selected':''}" data-source="${name}" data-type="${type}" aria-pressed="${assignment.type===type}">${title}</button>`).join('')}</div>`:'';
    return `<div class="field"><label>${labels[name]}${pin?` · ${expander?'channel 0–15':'BCM 0–27'}`:''}</label>${source}<div class="row"><button type="button" class="number" data-number="${name}" data-pin="${pin}">${current}</button>${expander?'<span class="address">0x58</span>':''}</div></div>`;
}
function options(name,values){return `<div class="option">${values.map(([key,title])=>`<button type="button" data-option="${name}" data-value="${key}" class="${String(config[name])===String(key)?'selected':''}">${title}</button>`).join('')}</div>`;}
function render(){
    let html='<div class="grid">';
    for(const [name,pin] of Object.entries(config.pins)){
        if(name==='button'&&!config.button)continue;
        html+=numeric(name,pin.number,true);
    }
    if(['valve','dc','stepper'].includes(choice)||(choice==='io'&&config.mode==='pulse'))html+=numeric('seconds',config.seconds);
    else html+='<p class="note">Runs the component main() loop until Stop.</p>';
    if(choice==='dc'){
        html+=numeric('duty',config.duty);
        if(config.pins.pin.type==='gpio')html+=numeric('frequency',config.frequency);
    }
    if(choice==='stepper')html+=numeric('steps',config.steps);
    html+='</div>';
    if(choice==='stepper')html+=options('direction',[['cw','Clockwise'],['ccw','Counterclockwise']]);
    if(choice==='rgb'){
        html+='<p class="note">Released color</p>';
        html+=options('color',config.colors.map(x=>[x,x.replaceAll('_',' ')]));
        if(config.button)html+='<p class="note">Pressed color</p>'+options('pressed_color',config.colors.map(x=>[x,x.replaceAll('_',' ')]));
        html+=options('active_high',[[false,'Direct LED (LOW = on)'],[true,'MOSFET driver (HIGH = on)']]);
        html+='<p class="note">Direct expander LEDs use 8-bit hardware current dimming for mixed colors. Common anode to 3.3 V, R/G/B cathodes to their selected channels. The switch input needs a 10 kΩ pull-up to 3.3 V and its other contact to GND.</p>';
        html+=`<label class="check"><input type="checkbox" id="use-button" ${config.button?'checked':''}>Change color while button is held</label>`;
    }
    if(choice==='acceleration')html+='<p class="note">I²C uses BCM 2 (SDA) and BCM 3 (SCL). Choose the device address:</p>'+options('address',[[24,'0x18'],[25,'0x19']]);
    if(choice==='io')html+=options('mode',[['pulse','Timed HIGH → LOW'],['read','Read input']]);
    if(choice==='dc'&&config.pins.pin.type==='expander')html+='<p class="note">Expander motor control: choose 0% (off) or 100% (on). PWM speed control requires Pi GPIO.</p>';
    if(choice==='distance')html+='<p class="note">Native BCM pins only. Echo needs safe 3.3 V level shifting.</p>';
    if(Object.values(config.pins).some(p=>p.type==='expander'))html+='<p class="note">Expander = AW9523 channel 0–15. Tap the channel number to choose a value. The board address is fixed at 0x58. I²C uses BCM 2/3.</p>';
    html+='<p class="note">Outputs stay inactive here and after Stop. Direct RGB LEDs idle HIGH (off); other outputs idle LOW. Run Test starts the component main(). Stop interrupts it and runs cleanup. Inputs remain inputs.</p>';
    $('settings').innerHTML=html; $('settings').disabled=running||pending;
    $('settings').querySelectorAll('[data-number]').forEach(button=>button.onclick=()=>openKeys(button.dataset.number,button.dataset.pin==='true'));
    $('settings').querySelectorAll('[data-source]').forEach(button=>button.onclick=()=>{const p=config.pins[button.dataset.source];p.type=button.dataset.type;if(p.number>15&&p.type==='expander')p.number=0;if(choice==='dc'&&p.type==='expander'&&![0,100].includes(config.duty))config.duty=100;render();});
    $('settings').querySelectorAll('[data-option]').forEach(button=>button.onclick=()=>{let v=button.dataset.value; if(v==='true'||v==='false')v=v==='true';if(button.dataset.option==='address')v=Number(v);config[button.dataset.option]=v;render();});
    if($('use-button'))$('use-button').onchange=event=>{config.button=event.target.checked;render();};
    prepareSelection();
}
function openKeys(name,pin){
    if(running||pending)return;
    edit={name,pin};value=String(pin?config.pins[name].number:config[name]);fresh=true;
    $('key-title').textContent=labels[name]+(pin?(config.pins[name].type==='gpio'?' · BCM 0–27':' · Expander 0–15'):'');
    $('key-value').textContent=value;$('keypad').hidden=false;
}
for(const key of ['1','2','3','4','5','6','7','8','9','Clear','0','⌫','.']){
    const b=document.createElement('button');b.textContent=key;b.onclick=()=>{
        if(key==='Clear'){value='';fresh=false;}
        else if(key==='⌫'){value=value.slice(0,-1);fresh=false;}
        else if(key==='.'){
            if(edit.pin||['steps','frequency'].includes(edit.name))return;
            if(fresh)value='';if(!value.includes('.'))value=(value||'0')+'.';fresh=false;
        }else{if(fresh)value='';if(value.length<8)value+=key;fresh=false;}
        $('key-value').textContent=value||'0';
    };$('keys').append(b);
}
$('key-done').onclick=()=>{
    if(!edit)return;
    const n=Number(value); const max=edit.pin?(config.pins[edit.name].type==='gpio'?27:15):({seconds:99,duty:100,frequency:1000,steps:1000}[edit.name]);
    const min=edit.pin||edit.name==='duty'?0:edit.name==='seconds'?.1:1;
    if(value===''||!Number.isFinite(n)||n<min||n>max||((edit.pin||['steps','frequency'].includes(edit.name))&&!Number.isInteger(n))){$('key-value').textContent=`Use ${min}–${max}`;fresh=true;return;}
    if(edit.pin)config.pins[edit.name].number=n;else config[edit.name]=n;
    $('keypad').hidden=true;edit=null;render();
};
$('key-cancel').onclick=()=>{$('keypad').hidden=true;edit=null;};
$('back').onclick=async()=>{
    if(running||pending)return;
    pending=true;prepared=false;++requestVersion;lockControls();
    try{
        await post('/api/test/release');
        choice=null;$('settings').hidden=true;$('menu').hidden=false;$('back').hidden=true;
        $('title').textContent='Component Test';$('status').textContent='Choose a component.';
    }catch(error){showError(error);}finally{pending=false;lockControls();}
};
function lockControls(){
    $('start').disabled=running||pending||!choice||!prepared;
    $('stop').disabled=!running;$('back').disabled=running||pending;
    $('settings').disabled=running||pending;
    $('menu').querySelectorAll('button').forEach(button=>button.disabled=running||pending);
}
async function prepareSelection(){
    prepared=false;pending=true;uiError=false;++requestVersion;lockControls();
    $('status').textContent='Setting selected outputs inactive…';
    try{update(await post('/api/test/prepare',config));}
    catch(error){showError(error);}
    finally{pending=false;lockControls();}
}
async function post(path,data={}){
    const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    if(r.status===204)return {};
    const result=await r.json();if(!r.ok)throw new Error(result.error||'Request failed');return result;
}
function showError(error){uiError=true;$('status').textContent=error.message;latest=error.message;$('log-output').textContent=latest;}
function update(state){
    if(uiError&&!state.running&&!running)return;
    uiError=false;
    running=state.running;prepared=state.prepared===true;$('status').textContent=state.status;
    lockControls();
    latest=state.output||'No test yet.';
    const log=$('log-output'),nearBottom=log.scrollHeight-log.scrollTop-log.clientHeight<50;
    log.textContent=latest;if(nearBottom)log.scrollTop=log.scrollHeight;
}
$('start').onclick=async()=>{
    if(!choice||running||pending||!prepared)return;
    uiError=false;pending=true;++requestVersion;lockControls();
    try{update(await post('/api/test/start',config));}
    catch(error){showError(error);}
    finally{pending=false;lockControls();}
};
async function stop(){uiError=false;try{update(await post('/api/test/stop'));}catch(error){showError(error);}}
$('stop').onclick=stop;$('log-stop').onclick=stop;
$('details').onclick=()=>{$('log').hidden=false;$('log-output').textContent=latest||'No test yet.';};$('log-close').onclick=()=>{$('log').hidden=true;};
async function cancelAndClose(){
    pending=true;prepared=false;++requestVersion;lockControls();
    $('cancel').disabled=true;$('log-cancel').disabled=true;
    $('status').textContent='Stopping and closing…';
    try{await post('/api/quit');}
    catch(error){showError(error);pending=false;lockControls();$('cancel').disabled=false;$('log-cancel').disabled=false;}
}
$('quit').onclick=cancelAndClose;
$('cancel').onclick=cancelAndClose;
$('log-cancel').onclick=cancelAndClose;
setInterval(async()=>{if(pending)return;const version=requestVersion;try{const r=await fetch('/api/test/status',{cache:'no-store'});if(r.ok){const state=await r.json();if(!pending&&version===requestVersion&&(choice||state.running||running))update(state);}}catch(error){if(running)showError(new Error('Server disconnected. Check cached logs.'));}},500);

// Mouse-only page navigation: a wheel or keyboard is never required.
function scrollTestPanel(id, direction) {
    const panel=id==='log-output'?$('log-output'):document.querySelector('main');
    panel.scrollBy({top:direction*Math.max(80,panel.clientHeight*.7),behavior:'smooth'});
}
$('page-up').onclick=()=>scrollTestPanel('settings',-1);
$('page-down').onclick=()=>scrollTestPanel('settings',1);
$('log-up').onclick=()=>scrollTestPanel('log-output',-1);
$('log-down').onclick=()=>scrollTestPanel('log-output',1);
