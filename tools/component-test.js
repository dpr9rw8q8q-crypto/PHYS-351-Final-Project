'use strict';
const $ = id => document.getElementById(id);
const catalog = {
    valve:{title:'Solenoid valve',sub:'One valve · timed opening'},
    valves:{title:'Valve calibration',sub:'Water + syrup · cup size · sweetness'},
    servo:{title:'MG996R servo',sub:'Angle · hold time · return to rest'},
    dc:{title:'DC motor',sub:'PWM speed and timed run'},
    stepper:{title:'Stepper / conveyor',sub:'Travel steps · timing · direction'},
    distance:{title:'Ultrasonic sensor',sub:'HC-SR04 live distance'},
    rgb:{title:'RGB light / button',sub:'Color + switch input'},
    acceleration:{title:'Accelerometer',sub:'LIS3DH live X / Y / Z'},
    io:{title:'GPIO / AW9523',sub:'Digital output or input'}
};
const defaults=window.componentTestDefaults;
const labels={angle:'Working angle (degrees)',rest_angle:'Rest angle (degrees)',water:'Water valve',syrup1:'Syrup 1 valve',syrup2:'Syrup 2 valve',cs:'SPI chip select',water_seconds:'Selected cup: water seconds',syrup1_seconds:'Syrup 1 seconds at 100%',syrup2_seconds:'Syrup 2 seconds at 100%',pin:'Control pin',step:'STEP pulses',direction:'DIR direction',enable:'ENABLE (LOW = on)',sleep:'SLEEP (LOW = off)',trig:'Trigger',echo:'Echo',red:'Red',green:'Green',blue:'Blue',button:'Button',seconds:'Test seconds',duty:'Duty % (0–100)',frequency:'PWM Hz (1–1000)',steps:'Full steps (1–100000)'};
let choice=null, config={}, running=false, pending=false, latest='', edit=null, value='', fresh=true, uiError=false, prepared=false, requestVersion=0;
function isValveDuration(name){return (choice==='valve'&&name==='seconds')||(choice==='valves'&&['water_seconds','syrup1_seconds','syrup2_seconds'].includes(name));}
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
    $('hint').hidden=key==='rgb';$('expander-help').hidden=key==='rgb';
    $('title').textContent=catalog[key].title; $('start').disabled=false;
    $('status').textContent='Setting selected outputs inactive…'; render();
}
function numeric(name,current,pin=false){
    const assignment=pin?config.pins[name]:null;
    const expander=assignment?.type==='expander';
    const source=pin&&!['distance','acceleration','servo'].includes(choice)?`<div class="row pin-source" role="group" aria-label="${labels[name]} board">${[['gpio','Pi GPIO'],['expander','Expander']].map(([type,title])=>`<button type="button" class="source ${assignment.type===type?'selected':''}" data-source="${name}" data-type="${type}" aria-pressed="${assignment.type===type}">${choice==='rgb'?(type==='gpio'?'Pi':'EXP'):title}</button>`).join('')}</div>`:'';
    return `<div class="field"><label>${labels[name]}${pin&&choice!=='rgb'?` · ${expander?'channel 0–15':'BCM 0–27'}`:''}</label>${source}<div class="row"><button type="button" class="number" data-number="${name}" data-pin="${pin}">${current}</button>${expander?'<span class="address">0x58</span>':''}</div></div>`;
}
function options(name,values){return `<div class="option">${values.map(([key,title])=>`<button type="button" data-option="${name}" data-value="${key}" class="${String(config[name])===String(key)?'selected':''}">${title}</button>`).join('')}</div>`;}
function colorBox(name,title,hint){
    const id='rgb-'+name;
    const choices=config.colors.map(color=>`<option value="${escapeText(color)}" ${config[name]===color?'selected':''}>${escapeText(color.replaceAll('_',' '))}</option>`).join('');
    return `<label class="color-box" for="${id}"><strong>${title}</strong><small>${hint}</small><select id="${id}" data-color="${name}" ${name==='pressed_color'&&!config.button?'disabled':''}>${choices}</select></label>`;
}

function render(){
    let html=choice==='acceleration'?'<div class="live-axes" aria-live="polite">'+['x','y','z'].map(axis=>`<div>${axis.toUpperCase()}<strong id="accel-${axis}">—</strong></div>`).join('')+'</div><p class="note" id="accel-reading-state">Run Test to read live acceleration in g.</p>':'';
    html+=choice==='rgb'?'<h2 class="settings-heading">Pins</h2>':'';
    html+=`<div class="grid ${choice==='rgb'?'rgb-pins-grid':''}">`;
    for(const [name,pin] of Object.entries(config.pins)){
        if(name==='button'&&!config.button)continue;
        html+=numeric(name,pin.number,true);
    }
    if(['valve','dc','stepper','servo'].includes(choice)||(choice==='io'&&config.mode==='pulse'))html+=numeric('seconds',config.seconds);
    else if(!['rgb','valves'].includes(choice))html+='<p class="note">Runs the component main() loop until Stop.</p>';
    if(choice==='valve')html+='<p class="note">Valve seconds: any finite value of 0 or more, with no fixed maximum. 0 keeps it off. Stop closes the valve early.</p>';
    if(choice==='dc'){
        html+=numeric('duty',config.duty);
        if(config.pins.pin.type==='gpio')html+=numeric('frequency',config.frequency);
    }
    if(choice==='stepper')html+=numeric('steps',config.steps);
    if(choice==='servo')html+=numeric('angle',config.angle)+numeric('rest_angle',config.rest_angle);
    html+='</div>';
    if(choice==='stepper')html+=options('direction',[['cw','Clockwise'],['ccw','Counterclockwise']])+'<p class="note">Steps set conveyor travel: 1 unit = 1 full motor step = 1 STEP pulse. Whole numbers only. Seconds / full steps sets the pulse period; expander communication adds overhead. Run moves in the selected direction, pauses 2 seconds, then returns in the opposite direction. Seconds applies to each leg. Keep steps fixed while tuning speed, or increase steps for more travel. Copy the final values into main.py conveyor_steps, conveyor_seconds, and conveyor_direction. DRV8825 STEP/DIR: RESET to 3.3 V; MODE0/1/2 LOW for full steps. Stop sets ENABLE HIGH and SLEEP LOW.</p>';
    if(choice==='rgb'){
        html+='<div class="color-boxes">'+colorBox('color','Idle color','When the button is released')+colorBox('pressed_color','Pressed color','While the button is held')+'</div>';
        html+='<p class="note">Runs until Stop. Releasing the button restores the idle color.</p>';
        html+='<details class="rgb-advanced"><summary>Wiring and test options</summary>';
        html+=options('active_high',[[false,'Direct LED (LOW = on)'],[true,'MOSFET driver (HIGH = on)']]);
        html+=`<label class="check"><input type="checkbox" id="use-button" ${config.button?'checked':''}>Change color while button is held</label>`;
        html+='<p class="note">Direct expander LEDs support mixed colors. Common anode to 3.3 V; R/G/B cathodes to their selected channels. The switch needs a 10 kΩ pull-up to 3.3 V and its other contact to GND.</p></details>';
    }
    if(choice==='valves'){
        html+='<h2 class="settings-heading">Opening times in seconds (tap to edit)</h2><div class="grid">';
        for(const name of ['water_seconds','syrup1_seconds','syrup2_seconds'])html+=numeric(name,config[name]);
        html+='</div><p class="note">Test target</p>'+options('target',[['drink','Complete drink'],['water','Water only'],['syrup1','Syrup 1 only'],['syrup2','Syrup 2 only']]);
        html+='<p class="note">Drink flavor</p>'+options('beverage',[['water','Water'],['syrup1','Syrup 1'],['syrup2','Syrup 2']]);
        html+='<p class="note">Cup size: water only</p>'+options('size',[['small','Small'],['medium','Medium'],['large','Large']]);
        html+='<p class="note">Valve seconds have no fixed maximum; 0 keeps a valve off. Sweetness: selected syrup only</p>'+options('sweetness',[[0,'0%'],[25,'25%'],[50,'50%'],[75,'75%'],[100,'100%']]);
        html+='<p class="note">Complete drink always adds water, then the selected syrup. Syrup time = 100% time × sweetness. Motors stay off. Changing cup size loads its water time from main.py; edit the time above to calibrate it. Copy your final times to main.py. Stop closes all valves.</p>';
    }
    if(choice==='servo')html+='<p class="note">GPIO13 (physical 33) by default. Move to the working angle, hold for Test seconds, then return to rest. PWM keeps the angle held. Stop also returns to rest before releasing GPIO. Range '+config.angle_min+'° to '+config.angle_max+'° is the command range, not verified travel. Beyond -83° to +75° uses estimates; PWM is bounded to 0.5–2.5 ms, so larger commands can saturate. Verify clearance and stop if the servo buzzes or stalls. Power from an external 5–6 V supply with shared ground.</p>';
    if(choice==='acceleration')html+='<p class="note">Hardware SPI1: SCK GPIO21, MOSI GPIO20, MISO GPIO19, CS GPIO23 by default. Enable dtoverlay=spi1-1cs and reboot first. No I²C address is used. Runs until Stop.</p>';
    if(choice==='io')html+=options('mode',[['pulse','Timed HIGH → LOW'],['read','Read input']]);
    if(choice==='dc'&&config.pins.pin.type==='expander')html+='<p class="note">Expander motor control: choose 0% (off) or 100% (on). PWM speed control requires Pi GPIO.</p>';
    if(choice==='distance')html+='<p class="note">Native BCM pins only. Echo needs safe 3.3 V level shifting.</p>';
    if(choice!=='rgb'&&Object.values(config.pins).some(p=>p.type==='expander'))html+='<p class="note">Expander = AW9523 channel 0–15. Tap the channel number to choose a value. The board address is fixed at 0x58. I²C uses BCM 2/3.</p>';
    if(choice!=='rgb')html+='<p class="note">Outputs stay inactive here and after Stop. Direct RGB LEDs idle HIGH (off); DRV8825 ENABLE idles HIGH (disabled). Other outputs idle LOW. Run Test starts the component main(). Stop interrupts it and runs cleanup. Inputs remain inputs.</p>';
    $('settings').innerHTML=html; $('settings').disabled=running||pending;
    $('settings').querySelectorAll('[data-number]').forEach(button=>button.onclick=()=>openKeys(button.dataset.number,button.dataset.pin==='true'));
    $('settings').querySelectorAll('[data-source]').forEach(button=>button.onclick=()=>{const p=config.pins[button.dataset.source];p.type=button.dataset.type;if(p.number>15&&p.type==='expander')p.number=0;if(choice==='dc'&&p.type==='expander'&&![0,100].includes(config.duty))config.duty=100;render();});
    $('settings').querySelectorAll('[data-option]').forEach(button=>button.onclick=()=>{let v=button.dataset.value; if(v==='true'||v==='false')v=v==='true';if(button.dataset.option==='sweetness')v=Number(v);if(button.dataset.option==='size')config.water_seconds=config.water_times[v];config[button.dataset.option]=v;render();});
    $('settings').querySelectorAll('[data-color]').forEach(select=>select.onchange=event=>{config[select.dataset.color]=event.target.value;render();});
    if($('use-button'))$('use-button').onchange=event=>{config.button=event.target.checked;render();};
    prepareSelection();
}
function openKeys(name,pin){
    if(running||pending)return;
    edit={name,pin};value=String(pin?config.pins[name].number:config[name]);fresh=true;
    $('key-title').textContent=labels[name]+(pin?(config.pins[name].type==='gpio'?' · BCM 0–27':' · Expander 0–15'):'');
    $('key-value').textContent=value;$('keypad').hidden=false;
}
for(const key of ['1','2','3','4','5','6','7','8','9','Clear','0','⌫','.','±']){
    const b=document.createElement('button');b.textContent=key;b.onclick=()=>{
        if(key==='±'){if(edit.pin||!['angle','rest_angle'].includes(edit.name))return;value=value.startsWith('-')?value.slice(1):'-'+(value||'0');fresh=false;}
        else if(key==='Clear'){value='';fresh=false;}
        else if(key==='⌫'){value=value.slice(0,-1);fresh=false;}
        else if(key==='.'){
            if(edit.pin||['steps','frequency'].includes(edit.name))return;
            if(fresh)value='';if(!value.includes('.'))value=(value||'0')+'.';fresh=false;
        }else{if(fresh)value='';if(isValveDuration(edit.name)||value.length<8)value+=key;fresh=false;}
        $('key-value').textContent=value||'0';
    };$('keys').append(b);
}
$('key-done').onclick=()=>{
    if(!edit)return;
    const valveTime=!edit.pin&&isValveDuration(edit.name);
    const n=Number(value); const max=valveTime?Infinity:edit.pin?(config.pins[edit.name].type==='gpio'?27:15):({seconds:99,duty:100,frequency:1000,steps:100000,angle:config.angle_max,rest_angle:config.angle_max,water_seconds:99,syrup1_seconds:99,syrup2_seconds:99}[edit.name]);
    const min=valveTime?0:['angle','rest_angle'].includes(edit.name)?config.angle_min:edit.pin||edit.name==='duty'||edit.name.endsWith('_seconds')?0:edit.name==='seconds'?.1:1;
    if(value===''||!Number.isFinite(n)||n<min||n>max||((edit.pin||['steps','frequency'].includes(edit.name))&&!Number.isInteger(n))){$('key-value').textContent=Number.isFinite(max)?`Use ${min}–${max}`:'Use a finite number of seconds ≥ 0';fresh=true;return;}
    if(edit.pin)config.pins[edit.name].number=n;else config[edit.name]=n;
    if(edit.name==='water_seconds')config.water_times[config.size]=n;
    $('keypad').hidden=true;edit=null;render();
};
$('key-cancel').onclick=()=>{$('keypad').hidden=true;edit=null;};
$('back').onclick=async()=>{
    if(running||pending)return;
    pending=true;prepared=false;++requestVersion;lockControls();
    try{
        await post('/api/test/release');
        choice=null;$('hint').hidden=false;$('expander-help').hidden=false;$('settings').hidden=true;$('menu').hidden=false;$('back').hidden=true;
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
    if(choice==='acceleration'){
        const sample=state.acceleration;
        for(const axis of ['x','y','z']){
            const value=sample?.[axis];
            $('accel-'+axis).textContent=Number.isFinite(value)?(value>=0?'+':'')+value.toFixed(3)+' g':'—';
        }
        $('accel-reading-state').textContent=sample?(state.running?'Live acceleration · runs until Stop':'Last reading · test stopped'):'Run Test to read live acceleration in g.';
    }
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
