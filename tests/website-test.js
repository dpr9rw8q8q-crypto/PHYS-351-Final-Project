'use strict';
const $=id=>document.getElementById(id);
let section=null,running=false,pending=false,testing=false,settings=null,output='No test yet.';
async function post(path,data={}){
    const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    if(response.status===204)return {};
    const result=await response.json();if(!response.ok)throw new Error(result.error||'Request failed');return result;
}
function order(){return {beverage:$('beverage').value,size:$('size').value,sugar:Number($('sugar').value)};}
function summary(){
    if(!settings||!section)return;
    if(section==='making'){
        const choice=order(),water=settings.water_seconds[choice.size],syrup=choice.beverage==='water'?0:settings.syrup_seconds[choice.beverage]*choice.sugar/100;
        $('summary').textContent=`Water ${water.toFixed(2)} s · syrup ${syrup.toFixed(2)} s · stir ${settings.stir_seconds.toFixed(2)} s. Real valves and motors will run.`;
    }else if(section==='servo')$('summary').textContent=`GPIO${settings.servo_pin} · ${settings.servo_rest_angle}° rest → ${settings.servo_stir_angle}° for ${settings.stir_seconds} s → rest. No DC motor.`;
    else if(section==='conveyor')$('summary').textContent=`${settings.conveyor_steps} full steps · ${settings.conveyor_seconds.toFixed(2)} s delay budget · ${settings.conveyor_direction}. Tune in Comp Test → Stepper / conveyor.`;
    else $('summary').textContent=section==='ultrasonic'?`TRIG GPIO${settings.sensor_trig} · ECHO GPIO${settings.sensor_echo}. Stops after detection; no other components run.`:'Shows leveling for at least 3 seconds, then ends on an in-range reading. No valves or motors run.';
}
function controls(){
    $('start').disabled=!section||pending||running;
    $('stop').disabled=!running||pending;$('back').disabled=running||pending;
    document.querySelectorAll('[data-section],select').forEach(element=>element.disabled=pending||running);
}
function state(value){running=value.running;$('status').textContent=value.status;output=value.output||'No errors logged.';$('output').textContent=output;controls();}
document.querySelectorAll('[data-section]').forEach(button=>button.onclick=()=>{
    if(pending||running)return;section=button.dataset.section;
    document.querySelectorAll('[data-section]').forEach(item=>item.classList.toggle('selected',item===button));
    $('order').hidden=section!=='making';summary();controls();
});
for(const id of ['beverage','size','sugar'])$(id).onchange=summary;
$('start').onclick=async()=>{
    if(!section||pending||running)return;
    pending=true;controls();
    try{
        const result=await post('/api/website-test/start',{section,order:order()});
        testing=true;document.body.classList.add('testing');
        $('display').src='/JScratch/canvas.html?website-test='+Date.now();$('display').hidden=false;
        for(const id of ['details','back','stop'])$(id).hidden=false;
        for(const id of ['start','up','down'])$(id).hidden=true;
        state(result);
    }catch(error){$('status').textContent=error.message;}
    finally{pending=false;controls();}
};
$('stop').onclick=async()=>{pending=true;controls();try{state(await post('/api/website-test/stop'));}catch(error){$('status').textContent=error.message;}finally{pending=false;controls();}};
$('back').onclick=()=>{
    if(running||pending)return;testing=false;document.body.classList.remove('testing');
    $('display').hidden=true;$('display').src='about:blank';
    for(const id of ['details','back','stop'])$(id).hidden=true;
    for(const id of ['start','up','down'])$(id).hidden=false;
    $('status').textContent='Choose another test. The previous test has ended.';controls();
};
$('details').onclick=()=>{$('details-panel').hidden=false;$('output').textContent=output;};
$('details-close').onclick=()=>{$('details-panel').hidden=true;};
$('quit').onclick=()=>post('/api/quit').catch(error=>{$('status').textContent=error.message;});
$('up').onclick=()=>document.querySelector('main').scrollBy({top:-120,behavior:'smooth'});
$('down').onclick=()=>document.querySelector('main').scrollBy({top:120,behavior:'smooth'});
setInterval(async()=>{
    if(!testing||pending)return;
    try{const response=await fetch('/api/website-test/status',{cache:'no-store'});if(response.ok)state(await response.json());}
    catch(error){$('status').textContent='Disconnected. Close this app and check its log.';}
},400);
fetch('/api/website-test/settings',{cache:'no-store'}).then(response=>response.json()).then(value=>{settings=value;summary();}).catch(()=>{$('status').textContent='Could not load settings. Reopen the tester.';});
