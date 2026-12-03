// Exercise menu requests and control gating without real GPIO or a browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {execFileSync}=require('node:child_process');
const defaults=JSON.parse(execFileSync('python3',['-c','import json; from tools.component_test import component_defaults; print(json.dumps(component_defaults()))'],{cwd:path.join(__dirname,'..'),encoding:'utf8'}));
class Element {
    constructor(){this.children=[];this.dataset={};this.hidden=false;this.innerHTML='';}
    set innerHTML(html){
        this.html=html;
        this.buttons=[...html.matchAll(/<(?:button|select)\b([^>]*)>/g)].map(match=>{
            const button=new Element();
            for(const [,key,value] of match[1].matchAll(/data-([\w-]+)="([^"]*)"/g))button.dataset[key]=value;
            return button;
        });
    }
    get innerHTML(){return this.html;}
    append(child){this.children.push(child);}
    querySelectorAll(selector){
        const name=selector.match(/^\[data-(.+)\]$/)?.[1];
        return name?this.buttons.filter(button=>name in button.dataset):this.children;
    }
}
async function main(){
    const elements=new Map(),requests=[];
    let response=null, failPrepare=false, poll;
    const context=vm.createContext({
        window:{componentTestDefaults:defaults},
        document:{getElementById:id=>{
            if(!elements.has(id))elements.set(id,new Element());
            return elements.get(id);
        },createElement:()=>new Element()},
        setInterval:fn=>{poll=fn;},
        fetch:async(url,options)=>{
            requests.push({url,data:options?.body?JSON.parse(options.body):null});
            if(response)return response;
            const failed=url.endsWith('/prepare')&&failPrepare;
            return {ok:!failed,status:failed?400:200,json:async()=>failed?{error:'GPIO busy'}:{running:url.endsWith('/start'),prepared:!url.endsWith('/start'),status:'Ready · outputs LOW'}};
        }
    });
    const run=code=>vm.runInContext(code,context);
    const flush=()=>new Promise(resolve=>setImmediate(resolve));
    const get=id=>elements.get(id);
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../tools/component-test.js'),'utf8'),context);
    run("select('valve')");
    assert.equal(requests[0].url,'/api/test/prepare');
    assert(get('start').disabled);
    await flush();
    assert(!get('start').disabled);
    // A pin edit must prepare again and cannot launch a test in parallel.
    const expander=get('settings').querySelectorAll('[data-source]').find(b=>b.dataset.type==='expander');
    let finish;
    response=new Promise(resolve=>{finish=resolve;});
    expander.onclick();
    assert(get('start').disabled);
    const count=requests.length;
    await get('start').onclick();
    assert.equal(requests.length,count);
    assert.equal(requests.at(-1).data.pins.pin.type,'expander');
    assert.equal(requests.at(-1).data.pins.pin.address,0x58);
    assert(get('settings').innerHTML.includes('0x58'));
    assert.equal(get('settings').querySelectorAll('[data-address]').length,0);
    finish({ok:true,status:200,json:async()=>({running:false,prepared:true,status:'Ready · outputs LOW'})});
    await flush();response=null;
    await get('start').onclick();
    assert.equal(requests.at(-1).url,'/api/test/start');
    assert(get('settings').disabled);
    run('running=false');
    await poll(); // completed worker restores menu outputs and enables Run
    assert(!get('start').disabled);
    await get('back').onclick();
    assert.equal(requests.at(-1).url,'/api/test/release');
    assert(get('settings').hidden);
    assert(get('start').disabled);
    // Failed GPIO preparation permits editing but never enables Run.
    failPrepare=true;
    run("select('stepper')");await flush();
    assert(get('start').disabled);
    assert(!get('settings').disabled);
    assert.equal(get('status').textContent,'GPIO busy');
    const previous=requests.length;
    await get('start').onclick();
    assert.equal(requests.length,previous);
    // A later status poll must not hide the failed preparation.
    await poll();assert(get('start').disabled);
    failPrepare=false;
    run("select('rgb')");await flush();
    const rgb=requests.at(-1).data;
    assert.equal(rgb.active_high,defaults.rgb.active_high);
    assert.equal(rgb.button,true);
    assert.equal(rgb.color,defaults.rgb.color);
    assert.equal(rgb.pressed_color,defaults.rgb.pressed_color);
    for(const [name,number] of [['red',1],['green',2],['blue',3],['button',4]]){
        assert.equal(rgb.pins[name].type,'expander');
        assert.equal(rgb.pins[name].number,number);
        assert.equal(rgb.pins[name].address,0x58);
    }
    assert(get('settings').innerHTML.includes('Direct LED (LOW = on)'));
    assert(get('settings').innerHTML.includes('<option value="orange"'));
    assert(get('settings').innerHTML.includes('<option value="purple"'));
    assert(!get('settings').querySelectorAll('[data-number]').some(button=>button.dataset.number==='seconds'));
    assert(get('settings').innerHTML.includes('until Stop'));
    const rgbHtml=get('settings').innerHTML;
    assert(rgbHtml.indexOf('data-number="button"')<rgbHtml.indexOf('Idle color'));
    assert(rgbHtml.indexOf('Idle color')<rgbHtml.indexOf('Pressed color'));
    get('settings').querySelectorAll('[data-color]').find(select=>select.dataset.color==='color').onchange({target:{value:'orange'}});
    await flush();
    assert.equal(requests.at(-1).data.color,'orange');
    assert.equal(requests.at(-1).data.pressed_color,defaults.rgb.pressed_color);
    get('settings').querySelectorAll('[data-color]').find(select=>select.dataset.color==='pressed_color').onchange({target:{value:'purple'}});
    await flush();
    assert.equal(requests.at(-1).data.color,'orange');
    assert.equal(requests.at(-1).data.pressed_color,'purple');
    run("select('dc')");await flush();
    get('settings').querySelectorAll('[data-source]').find(button=>button.dataset.type==='expander').onclick();
    await flush();
    assert.equal(requests.at(-1).data.duty,100);
    assert(get('settings').querySelectorAll('[data-number]').some(button=>button.dataset.number==='seconds'));
    assert(!get('settings').querySelectorAll('[data-number]').some(button=>button.dataset.number==='frequency'));
    console.log('Component menu: preparation, pin changes, Run gating, completion, Back, and hardware errors passed.');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
