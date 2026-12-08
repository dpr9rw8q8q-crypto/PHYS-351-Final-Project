// Exercise calibration controls and SPI selection without accessing GPIO.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const root = path.join(__dirname, '..');
const defaults = JSON.parse(execFileSync('python3', ['-c', 'import json; from tools.component_test import component_defaults; print(json.dumps(component_defaults()))'], {cwd:root, encoding:'utf8'}));
// Pin assignments are editable in main.py; verify the menu follows them.
const stepperPins = JSON.parse(execFileSync('python3', ['-c', 'import json; from main import SETTINGS; print(json.dumps([pin.number for pin in (SETTINGS.stepper_step, SETTINGS.stepper_dir, SETTINGS.stepper_enable, SETTINGS.stepper_sleep)]))'], {cwd:root, encoding:'utf8'}));
const valvePins = JSON.parse(execFileSync('python3', ['-c', 'import json; from main import SETTINGS; print(json.dumps([pin.number for pin in (SETTINGS.water_pin, SETTINGS.syrup1_pin, SETTINGS.syrup2_pin)]))'], {cwd:root, encoding:'utf8'}));
class Element {
    constructor() { this.children=[]; this.dataset={}; this.hidden=false; }
    set innerHTML(html) {
        this.html=html;
        this.buttons=[...html.matchAll(/<(?:button|select)\b([^>]*)>/g)].map(match=>{
            const button=new Element();
            for (const [,key,value] of match[1].matchAll(/data-([\w-]+)="([^"]*)"/g)) button.dataset[key]=value;
            return button;
        });
    }
    get innerHTML() { return this.html; }
    append(child) { this.children.push(child); }
    querySelectorAll(selector) {
        const name=selector.match(/^\[data-(.+)\]$/)?.[1];
        return name?this.buttons.filter(button=>name in button.dataset):this.children;
    }
}
(async()=>{
    const elements=new Map(), requests=[];
    const get=id=>{ if (!elements.has(id)) elements.set(id,new Element()); return elements.get(id); };
    const context=vm.createContext({window:{componentTestDefaults:defaults},
        document:{getElementById:get,createElement:()=>new Element()},setInterval:()=>{},
        fetch:async(url,options)=>{
            requests.push({url,data:JSON.parse(options.body)});
            return {ok:true,status:200,json:async()=>({running:false,prepared:true,status:'Ready'})};
        }});
    const run=code=>vm.runInContext(code,context);
    const flush=()=>new Promise(resolve=>setImmediate(resolve));
    const option=(name,value)=>get('settings').querySelectorAll('[data-option]').find(b=>b.dataset.option===name&&b.dataset.value===value);
    vm.runInContext(fs.readFileSync(path.join(root,'tools/component-test.js'),'utf8'),context);
    assert.equal(get('menu').children.length,9);
    run("select('valves')"); await flush();
    assert.deepEqual(Object.keys(requests.at(-1).data.pins),['water','syrup1','syrup2']);
    assert.deepEqual(Object.values(requests.at(-1).data.pins).map(p=>p.number),valvePins);
    option('size','large').onclick(); await flush();
    assert.equal(requests.at(-1).data.water_seconds,defaults.valves.water_times.large);
    const largeWater=requests.at(-1).data.water_seconds;
    option('sweetness','25').onclick(); await flush();
    assert.equal(requests.at(-1).data.sweetness,25);
    assert.equal(requests.at(-1).data.water_seconds,largeWater);
    run("openKeys('water_seconds',false); value='7.25'");
    get('key-done').onclick(); await flush();
    assert.equal(requests.at(-1).data.water_seconds,7.25);
    option('size','small').onclick(); await flush();
    option('size','large').onclick(); await flush();
    assert.equal(requests.at(-1).data.water_seconds,7.25);
    for(const field of ['water_seconds','syrup1_seconds','syrup2_seconds']) {
        run(`openKeys('${field}',false); value='3600.5'`);get('key-done').onclick();await flush();
        assert.equal(requests.at(-1).data[field],3600.5);
    }
    run("openKeys('water_seconds',false); value=''; fresh=false");
    for(const digit of '123456789')get('keys').children.find(button=>button.textContent===digit).onclick();
    get('key-done').onclick();await flush();
    assert.equal(requests.at(-1).data.water_seconds,123456789);
    run("openKeys('syrup1_seconds',false); value='-1'");get('key-done').onclick();await flush();
    assert.equal(get('key-value').textContent,'Use a finite number of seconds ≥ 0');
    get('key-cancel').onclick();
    option('target','syrup2').onclick(); await flush();
    await get('start').onclick();
    assert.equal(requests.at(-1).url,'/api/test/start');
    assert.equal(requests.at(-1).data.target,'syrup2');
    assert.equal(requests.at(-1).data.sweetness,25);
    run("select('valve')");await flush();
    for(const seconds of [0,.001,180,3600.5]) {
        run(`openKeys('seconds',false); value='${seconds}'`);get('key-done').onclick();await flush();
        assert.equal(requests.at(-1).data.seconds,seconds);
    }
    run("openKeys('seconds',false); value='Infinity'");get('key-done').onclick();await flush();
    assert.equal(get('key-value').textContent,'Use a finite number of seconds ≥ 0');
    get('key-cancel').onclick();
    run("select('acceleration')"); await flush();
    assert.deepEqual(Object.keys(requests.at(-1).data.pins),['cs']);
    assert.equal(requests.at(-1).data.pins.cs.number,23);
    assert(!get('settings').querySelectorAll('[data-source]').length);
    assert(!get('settings').innerHTML.includes('0x18'));
    assert(get('settings').innerHTML.includes('Hardware SPI1'));
    run("update({running:true,prepared:false,status:'Running',acceleration:{x:0.012,y:-0.034,z:1.001}})");
    assert.equal(get('accel-x').textContent,'+0.012 g');
    assert.equal(get('accel-y').textContent,'-0.034 g');
    assert.equal(get('accel-z').textContent,'+1.001 g');
    assert.equal(get('stop').disabled,false);
    run("update({running:false,prepared:true,status:'Stopped',acceleration:{x:0.012,y:-0.034,z:1.001}})");
    assert.equal(get('accel-reading-state').textContent,'Last reading · test stopped');
    run("select('stepper')");await flush();
    assert.deepEqual(Object.keys(requests.at(-1).data.pins),['step','direction','enable','sleep']);
    assert.deepEqual(Object.values(requests.at(-1).data.pins).map(pin=>pin.number),stepperPins);
    assert(get('settings').innerHTML.includes('DRV8825 STEP/DIR'));
    assert(get('settings').innerHTML.includes('ENABLE HIGH'));
    run("openKeys('steps',false); value='2400'");get('key-done').onclick();await flush();
    assert.equal(requests.at(-1).data.steps,2400);
    assert.equal(requests.at(-1).data.seconds,defaults.stepper.seconds);
    assert(get('settings').innerHTML.includes('Steps set conveyor travel'));
    assert(get('settings').innerHTML.includes('Full steps (1–100000)'));
    assert(get('settings').innerHTML.includes('1 unit = 1 full motor step = 1 STEP pulse'));
    run("select('servo')");await flush();
    assert.equal(requests.at(-1).data.pins.pin.number,13);
    assert.equal(get('settings').querySelectorAll('[data-source]').length,0);
    run("openKeys('angle',false); value='-30'");get('key-done').onclick();await flush();
    assert.equal(requests.at(-1).data.angle,-30);
    assert.equal(requests.at(-1).data.rest_angle,0);
    assert(get('settings').innerHTML.includes('return to rest'));
    assert.equal(defaults.servo.angle_min,-140);
    assert.equal(defaults.servo.angle_max,140);
    for(const angle of [-140,-100,140]) {
        run(`openKeys('angle',false); value='${angle}'`);get('key-done').onclick();await flush();
        assert.equal(requests.at(-1).data.angle,angle);
    }
    run("openKeys('angle',false); value='-141'");get('key-done').onclick();await flush();
    assert.equal(get('key-value').textContent,'Use -140–140');
    assert.equal(requests.at(-1).data.angle,140);

    console.log('Calibration, conveyor, servo angle, and live SPI controls passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
