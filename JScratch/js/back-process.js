// back-process.js

const ENGINE={
    width:540,height:360,centerX:0,centerY:0,viewWidth:540,viewHeight:360,unitScale:1,baseUnitScale:1,baseViewWidth:540,baseViewHeight:360,renderStats:{drawn:0,culled:0},pixelRatio:1,displayWidth:540,displayHeight:360,displayScale:1,
    background:"#000000",backgroundImage:null,backgroundLoaded:false,backgroundScale:1,backgroundCostume:"",
    backgroundEffects:{brightness:0,ghost:0,color:0},sprites:Object.create(null),clones:[],sounds:Object.create(null),variables:Object.create(null),lists:Object.create(null),
    running:true,lastTime:0,deltaTime:0,camera:{x:0,y:0},scripts:[],program:[],startScripts:[],broadcasts:Object.create(null),blocks:Object.create(null),
    mobile:false,buildingBlock:false,_blockId:0,audioContext:null,audioUnlocked:false,audioPending:[],
    masterGain:null,backgroundEffectCanvas:null,backgroundEffectCacheKey:null,fps:60,frameInterval:1000/60,
    lastRender:0,spriteOrderDirty:true,spriteOrder:[],resizeCanvas:null,resizeFrame:null,cloneId:0
};

const canvas=document.getElementById("game-canvas"),ctx=canvas.getContext("2d",{alpha:false});
ctx.imageSmoothingEnabled=false;
ctx.imageSmoothingQuality="high";
canvas.style.touchAction="none";
canvas.style.userSelect=canvas.style.webkitUserSelect="none";
canvas.addEventListener("wheel",event=>{if(event.ctrlKey)event.preventDefault();},{passive:false});
canvas.addEventListener("touchmove",event=>{if(event.touches.length>1)event.preventDefault();},{passive:false});

// SPI outputs can deliver requestAnimationFrame callbacks at their slow scanout
// rate. Use one bounded timer for Pi animation instead of waiting for vsync.
function requestRuntimeFrame(callback){
    const fps=Number(canvas.dataset?.targetFps);
    return fps>0?setTimeout(()=>callback(performance.now()),1000/fps):requestAnimationFrame(callback);
}
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const delay=ms=>new Promise(r=>setTimeout(r,ms));
const frame=c=>runtimeWait(0,c,true);


/* VALUES / BLOCKS */

const resolvingValues=new WeakSet();
function resolveValue(v,c=null){
    if(!v||typeof v!=="object")return v??"";
    if(resolvingValues.has(v))throw new Error("Cyclic reporter: "+(v.operator||v.type));
    resolvingValues.add(v);
    try{return resolveValueInternal(v,c);}finally{resolvingValues.delete(v);}
}
function resolveValueInternal(v,c=null){
    if(v==null)return"";
    if(typeof v!=="object")return v;
    switch(v.type){
        case"variable":
            return ENGINE.variables[String(resolveValue(v.name,c))]??"";
        case"privateVariable":
            return c?.privateVariables?.[String(resolveValue(v.name,c))]??"";
        case"spriteVariable":{
            const s=getContextSprite(v.spriteName,c,false);
            return s?.variables?.[String(resolveValue(v.varName,c))]??"";
        }
        case"cloneVariable":{
            const clone=c?.clone;
            return clone?.isClone?clone.variables?.[String(resolveValue(v.varName,c))]??"":"";
        }
        case"cloneName":
            return c?.clone?.isClone?c.clone.cloneName:"";
        case"cloneId":
            return c?.clone?.isClone?c.clone.cloneId:"";
        case"join":
            return(v.values||[]).map(x=>resolveValue(x,c)).join("");
        case"value":
            return resolveValue(v.value,c);
        case"operator":{
            const b=ENGINE.blocks[v.operator];
            return b?.reporter?b.reporter(v,c):typeof v.evaluate==="function"?v.evaluate(c):unknownReporter(v.operator);
        }
    }
    return v;
}

function unknownReporter(type){throw new Error("Unknown reporter: "+type);}

function resolveSpriteName(name,c=null){
    const v=resolveValue(name,c),n=String(v??"");
    if(c?.clone?.isClone){
        if(n.trim().toLowerCase()==="self")return c.clone;
        if(n===c.clone.cloneName)return c.clone;
    }
    return n;
}

function getContextSprite(name,c=null,prepare=true){
    const target=resolveSpriteName(name,c);
    if(target?.isClone){if(prepare)target.prepareFrame?.();return target;}
    const sprite=ENGINE.sprites[target]||(String(target).includes("#")?ENGINE.clones.find(s=>!s.deleted&&s.cloneIdName===target):null);
    if(prepare)sprite?.prepareFrame?.();return sprite||null;
}

// Canvas/screen modes use logical center distances from full-box/bounded-screen edges. Geometry for
// sensing/solids is projected into world coordinates so mixed modes can interact.
function isCanvasSprite(sprite){return sprite.coordinateMode==="canvas"||sprite.coordinateMode==="screen";}
function stageVisibleArea(){
    const width=Math.min(ENGINE.baseViewWidth,ENGINE.width);
    return {left:(ENGINE.baseViewWidth-width)/2,width,height:ENGINE.height};
}
function spriteCanvasArea(sprite){
    if(sprite.coordinateMode==="screen")return stageVisibleArea();
    return {left:(ENGINE.baseViewWidth-ENGINE.width)/2,width:ENGINE.width,height:ENGINE.height};
}
function spriteCanvasHalfExtents(sprite){
    const angle=(Number(sprite.rotation)||0)*Math.PI/180;
    const width=Math.abs(sprite.width*(sprite.flipX??1)),height=Math.abs(sprite.height*(sprite.flipY??1));
    return {x:(Math.abs(Math.cos(angle))*width+Math.abs(Math.sin(angle))*height)/2,
        y:(Math.abs(Math.sin(angle))*width+Math.abs(Math.cos(angle))*height)/2};
}
function spriteCanvasPosition(sprite){
    const area=spriteCanvasArea(sprite);
    return {x:area.left+(sprite.coordinateHorizontal==="right"?area.width-sprite.x:sprite.x),
        y:sprite.coordinateVertical==="bottom"?area.height-sprite.y:sprite.y};
}
function getSpriteWorldGeometry(sprite){
    sprite.prepareFrame?.();
    if(!isCanvasSprite(sprite))return sprite;
    const factor=ENGINE.baseUnitScale/ENGINE.unitScale,position=spriteCanvasPosition(sprite);
    return {x:ENGINE.camera.x+(position.x*ENGINE.baseUnitScale-canvas.width/2)/ENGINE.unitScale,
        y:ENGINE.camera.y-(position.y*ENGINE.baseUnitScale-canvas.height/2)/ENGINE.unitScale,
        width:sprite.width*factor,height:sprite.height*factor,rotation:sprite.rotation,flipX:sprite.flipX,flipY:sprite.flipY};
}
function worldPointForSprite(sprite,x,y){
    if(!isCanvasSprite(sprite))return {x,y};
    const px=((x-ENGINE.camera.x)*ENGINE.unitScale+canvas.width/2)/ENGINE.baseUnitScale;
    const py=(-(y-ENGINE.camera.y)*ENGINE.unitScale+canvas.height/2)/ENGINE.baseUnitScale;
    const area=spriteCanvasArea(sprite),localX=px-area.left;
    return {x:sprite.coordinateHorizontal==="right"?area.width-localX:localX,
        y:sprite.coordinateVertical==="bottom"?area.height-py:py};
}
function spriteTargetPosition(sprite,target){const p=getSpriteWorldGeometry(target);return worldPointForSprite(sprite,p.x,p.y);}
function spriteMotionToWorld(sprite,x,y){
    const fixed=isCanvasSprite(sprite),f=fixed?ENGINE.baseUnitScale/ENGINE.unitScale:1;
    return {x:x*f*(fixed&&sprite.coordinateHorizontal==="right"?-1:1),y:y*f*(fixed&&sprite.coordinateVertical!=="bottom"?-1:1)};
}
function spriteMotionFromWorld(sprite,x,y){
    const fixed=isCanvasSprite(sprite),f=fixed?ENGINE.unitScale/ENGINE.baseUnitScale:1;
    return {x:x*f*(fixed&&sprite.coordinateHorizontal==="right"?-1:1),y:y*f*(fixed&&sprite.coordinateVertical!=="bottom"?-1:1)};
}
function markSpriteDeleted(sprite){
    if(!sprite||sprite.deleted)return;
    sprite.deleted=true;sprite.visible=false;sprite.touchable=false;sprite.onDelete?.();
}
function removeSpriteObject(sprite){
    if(!sprite||sprite.deleted)return;
    markSpriteDeleted(sprite);
    if(sprite.isClone){const index=ENGINE.clones.indexOf(sprite);if(index>=0)ENGINE.clones.splice(index,1);}
    else if(ENGINE.sprites[sprite.name]===sprite)delete ENGINE.sprites[sprite.name];
    ENGINE.spriteOrderDirty=true;releaseInactiveWaiters();
}

function getAllSprites(){
    return[
        ...Object.values(ENGINE.sprites),
        ...ENGINE.clones.filter(c=>!c.deleted)
    ];
}

function getSprites(){
    ENGINE.clones=ENGINE.clones.filter(c=>!c.deleted);
    return getAllSprites()
        .filter(s=>s.visible&&!s.deleted)
        .map(s=>s.isClone?s.cloneIdName:s.name);
}

// Monotonic IDs avoid a full clone scan on every spawn and stale ID reuse.
function getFreeCloneId(){return ++ENGINE.cloneId;}

function registerBlock(type,handler,options={}){
    if(type)ENGINE.blocks[type]={
        execute:typeof handler==="function"?handler:null,
        reporter:typeof options.reporter==="function"?options.reporter:null
    };
}

const registerReporter=(type,fn)=>registerBlock(type,null,{reporter:fn});

function createBlock(type,data={}){
    return{type,_id:++ENGINE._blockId,_handled:false,...data};
}

const createReporter=(type,data={})=>({type:"operator",operator:type,...data});


/* PROGRAM */

const programMembership=new Set(),removedProgramBlocks=new Set();
let trackedProgram=ENGINE.program;
function syncProgramMembership(){if(trackedProgram!==ENGINE.program){trackedProgram=ENGINE.program;programMembership.clear();removedProgramBlocks.clear();for(const block of ENGINE.program)programMembership.add(block);}}
ENGINE.recordBlock=b=>{
    syncProgramMembership();
    if(b&&typeof b==="object"&&!programMembership.has(b)){programMembership.add(b);ENGINE.program.push(b);}
    removedProgramBlocks.delete(b);return b;
};
ENGINE.removeTopLevelBlock=b=>{if(programMembership.has(b))removedProgramBlocks.add(b);};
function compactProgram(){if(removedProgramBlocks.size){ENGINE.program=ENGINE.program.filter(b=>!removedProgramBlocks.has(b));removedProgramBlocks.forEach(b=>programMembership.delete(b));removedProgramBlocks.clear();trackedProgram=ENGINE.program;}}
ENGINE.absorbBlocks=bs=>{if(Array.isArray(bs))bs.forEach(ENGINE.absorbBlock);while(removedProgramBlocks.has(ENGINE.program.at(-1))){const block=ENGINE.program.pop();removedProgramBlocks.delete(block);programMembership.delete(block);}};
ENGINE.absorbBlock=b=>{if(!b||typeof b!=="object")return;ENGINE.removeTopLevelBlock(b);absorbNested(b);};
function absorbNested(b){
    const pending=[b],visited=new Set();
    while(pending.length){const item=pending.pop();if(!item||typeof item!=="object"||visited.has(item))continue;visited.add(item);
        for(const value of Object.values(item)){const children=Array.isArray(value)?value:[value];for(const child of children)if(child?.type){ENGINE.removeTopLevelBlock(child);pending.push(child);}}
    }
}

function markBlockTreeHandled(b){
    const pending=[b],visited=new WeakSet();
    while(pending.length){
        const item=pending.pop();if(!item||typeof item!=="object"||visited.has(item))continue;
        visited.add(item);if(!Array.isArray(item))item._handled=true;
        for(const value of Object.values(item))if(value&&typeof value==="object"&&(Array.isArray(value)||value.type))pending.push(value);
    }
}


/* AUDIO */

function initAudio(){
    if(ENGINE.audioContext)return ENGINE.audioContext;
    const C=window.AudioContext||window.webkitAudioContext;
    if(!C)return null;
    try{
        const ac=ENGINE.audioContext=new C();
        ENGINE.audioUnlocked=ac.state==="running";
        ENGINE.masterGain=ac.createGain();
        ENGINE.masterGain.connect(ac.destination);
        return ac;
    }catch(e){
        console.warn("Could not initialize audio:",e);
        return null;
    }
}

async function unlockAudio(){
    const ac=initAudio();
    if(!ac)return;
    try{
        if(ac.state!=="running")await ac.resume();
        ENGINE.audioUnlocked=ac.state==="running";
        if(ENGINE.audioUnlocked)flushPendingSounds();
    }catch(e){console.warn("Could not unlock audio:",e);}
}

function flushPendingSounds(){
    const p=ENGINE.audioPending.splice(0);
    p.forEach(x=>{if(contextActive(x.c)&&x.generation===(x.sound.playbackGeneration||0))playSoundInternal(x.sound,x.c);});
}

["pointerdown","touchstart","mousedown","keydown"].forEach(e=>
    document.addEventListener(e,unlockAudio,{passive:true})
);

async function loadSoundBuffer(sound){
    const ac=ENGINE.audioContext;if(!ac||!sound?.path)return null;
    if(sound.buffer&&sound.bufferPath===sound.path)return sound.buffer;
    const path=sound.path;if(sound.loadingPath===path&&sound.loading)return sound.loading;
    sound.loadingPath=path;
    const loading=(async()=>{try{const response=await fetch(path);if(!response.ok)throw Error(`HTTP ${response.status}`);const buffer=await ac.decodeAudioData(await response.arrayBuffer());if(sound.path===path){sound.buffer=buffer;sound.bufferPath=path;}return buffer;}catch(error){console.warn('Could not load sound:',sound.name,path,error);return null;}})();
    sound.loading=loading;try{return await loading;}finally{if(sound.loading===loading){sound.loading=null;sound.loadingPath='';}}
}

function removeSoundInstance(sound,instance){
    const i=sound.instances.indexOf(instance);
    if(i>=0)sound.instances.splice(i,1);
}

function disconnectSound(instance){
    try{
        instance.source.disconnect();
        instance.gain.disconnect();
        instance.panner.disconnect();
    }catch{}
}

async function playSoundInternal(sound,c=null){
    const generation=sound.playbackGeneration||0;
    const runId=ENGINE.runId;
    const ac=initAudio();
    if(!ac)return;
    if(ac.state!=="running"){
        ENGINE.audioPending.push({sound,c,generation});
        return;
    }
    const buffer=await loadSoundBuffer(sound);
    if(runId!==ENGINE.runId||!contextActive(c)||generation!==(sound.playbackGeneration||0))return;
    if(!buffer||!ENGINE.running)return;
    const source=ac.createBufferSource(),gain=ac.createGain(),panner=ac.createStereoPanner();
    source.buffer=buffer;
    source.detune.value=clamp(Number(sound.pitch)||0,-100,100)*12;
    source.playbackRate.value=Math.max(0,Number(sound.speed)||100)/100;
    gain.gain.value=clamp(Number(sound.volume)||0,0,100)/100;
    panner.pan.value=clamp(Number(sound.pan)||0,-100,100)/100;
    source.connect(gain);
    gain.connect(panner);
    panner.connect(ENGINE.masterGain);
    const instance={source,gain,panner,stopped:false};
    sound.instances.push(instance);
    const cleanup=()=>{
        if(instance.stopped)return;
        instance.stopped=true;
        removeSoundInstance(sound,instance);
        disconnectSound(instance);
    };
    source.onended=cleanup;
    try{source.start()}catch(e){
        cleanup();
        console.warn("Could not play sound:",sound.name,e);
    }
}

function stopSoundInstance(instance){
    if(!instance||instance.stopped)return;
    instance.stopped=true;
    try{instance.source.stop()}catch{}
    disconnectSound(instance);
}


/* COLOR / EFFECTS */

function rgbToHsl(r,g,b){
    r/=255;g/=255;b/=255;
    const max=Math.max(r,g,b),min=Math.min(r,g,b),l=(max+min)/2;
    if(max===min)return[0,0,l];
    const d=max-min,s=l>.5?d/(2-max-min):d/(max+min);
    let h=max===r?(g-b)/d+(g<b?6:0):max===g?(b-r)/d+2:(r-g)/d+4;
    return[h/6,s,l];
}

function hueToRgb(p,q,t){
    if(t<0)t++;
    if(t>1)t--;
    return t<1/6?p+(q-p)*6*t:t<1/2?q:t<2/3?p+(q-p)*(2/3-t)*6:p;
}

function hslToRgb(h,s,l){
    if(!s)return[l*255,l*255,l*255];
    const q=l<.5?l*(1+s):l+s-l*s,p=2*l-q;
    return[
        Math.round(hueToRgb(p,q,h+1/3)*255),
        Math.round(hueToRgb(p,q,h)*255),
        Math.round(hueToRgb(p,q,h-1/3)*255)
    ];
}

function applyImageEffects(image,effects,cache,getKey,setKey,key){
    if(!(image?.naturalWidth||image?.width))return null;

    const br=clamp(Number(effects.brightness)||0,-100,100);
    const color=clamp(Number(effects.color)||0,0,100);
    const ghost=clamp(Number(effects.ghost)||0,0,100);

    if(!br&&!color)return{source:image,ghost};

    const w=Math.max(1,Math.ceil(image.naturalWidth||image.width));
    const h=Math.max(1,Math.ceil(image.naturalHeight||image.height));

    if(cache.width!==w||cache.height!==h){
        cache.width=w;
        cache.height=h;
        setKey(null);
    }

    const cacheKey=`${key}|${w}|${h}|${br}|${color}`;
    if(getKey()===cacheKey)return{source:cache,ghost};

    const c=cache.getContext("2d",{willReadFrequently:true});
    c.clearRect(0,0,w,h);
    c.drawImage(image,0,0,w,h);

    let img;
    try{img=c.getImageData(0,0,w,h)}
    catch{
        setKey(null);
        return{source:image,ghost};
    }

    const d=img.data;
    const m=1+br/100;
    const hs=color/100;

    for(let i=0;i<d.length;i+=4){
        if(!d[i+3])continue;

        let r=d[i],g=d[i+1],b=d[i+2];

        if(br!==0){
            r=clamp(Math.round(r*m),0,255);
            g=clamp(Math.round(g*m),0,255);
            b=clamp(Math.round(b*m),0,255);
        }

        if(color){
            const hsl=rgbToHsl(r,g,b);
            [r,g,b]=hslToRgb((hsl[0]+hs)%1,hsl[1],hsl[2]);
        }

        d[i]=r;
        d[i+1]=g;
        d[i+2]=b;
    }

    c.putImageData(img,0,0);
    setKey(cacheKey);
    return{source:cache,ghost};
}

function createEffectCanvas(sprite){
    return sprite.effectCanvas||=document.createElement("canvas");
}

function applySpriteEffects(sprite){
    const c=createEffectCanvas(sprite),frame=getImageFrame(sprite.image);

    return applyImageEffects(
        frame.source,sprite.effects||{},c,
        ()=>sprite.effectCacheKey,
        v=>sprite.effectCacheKey=v,
        sprite.costume+"|"+frame.version
    );
}

function applyCanvasEffects(){
    const image=ENGINE.backgroundImage;
    if(!image?.naturalWidth)return null;

    const c=ENGINE.backgroundEffectCanvas||=document.createElement("canvas"),frame=getImageFrame(image);

    return applyImageEffects(
        frame.source,ENGINE.backgroundEffects||{},c,
        ()=>ENGINE.backgroundEffectCacheKey,
        v=>ENGINE.backgroundEffectCacheKey=v,
        ENGINE.backgroundCostume+"|"+frame.version
    );
}


/* SPRITE */

class Sprite{
    constructor(name,clone=false){
        const cloneId=clone?getFreeCloneId():0;
        Object.assign(this,{
            name,x:0,y:0,visible:true,costume:null,image:null,scale:1,width:160,height:160,
            loaded:false,opacity:1,rotation:0,flipX:1,flipY:1,coordinateMode:"world",coordinateHorizontal:"left",coordinateVertical:"top",
            solidCollision:{enabled:false,targets:[],blocked:false,contacts:[]},
            effects:{brightness:0,ghost:0,color:0},layer:0,variables:Object.create(null),
            privateVariables:Object.create(null),velocityX:0,velocityY:0,
            imageCache:Object.create(null),costumeCacheOrder:[],effectCanvas:null,effectCacheKey:null,
            touchable:true,isClone:clone,cloneName:clone?name:"",cloneId,
            cloneIdName:clone?`${name}#${cloneId}`:"",cloneOf:clone?name:null,
            cloneContext:null,deleted:false
        });
        const context=ENGINE.spriteSetupContext;
        if(context){
            this.pendingPresentation=context;
            (context.pendingSprites??=new Set()).add(this);
        }
    }

    setCostume(path,scale=1){
        path=String(path??"");
        scale=Number(scale);
        if(!Number.isFinite(scale)||scale<=0)scale=1;

        if(!path){
            this.costume="";
            this.image=null;
            this.loaded=false;
            this.effectCacheKey=null;
            return;
        }

        this.costume=path;
        this.scale=scale;
        this.effectCacheKey=null;

        const cached=this.imageCache[path];

        if(cached){
            this.image=cached;
            this.loaded=cached.complete&&cached.naturalWidth>0;

            if(this.loaded){
                this.updateSize();

            }

            return;
        }

        const asset=loadImageAsset(path),image=asset.image;
        this.imageCache[path]=image;
        this.costumeCacheOrder.push(path);
        if(this.costumeCacheOrder.length>4){const old=this.costumeCacheOrder.shift();if(old!==path)delete this.imageCache[old];}
        this.image=image;this.loaded=image.complete&&image.naturalWidth>0;
        if(this.loaded){this.updateSize();}
        asset.ready.then(()=>{
            if(this.image===image&&this.costume===path){this.loaded=true;this.effectCacheKey=null;this.updateSize();}
        }).catch(()=>console.warn("Could not load costume:",path));
    }

    updateSize(){
        if(!this.image?.naturalWidth)return;

        const width=160*this.scale;
        const height=width*this.image.naturalHeight/this.image.naturalWidth;

        /*
         * x/y are always the sprite CENTER.
         * Width and height change around that center.
         * No position correction is performed here.
         */
        this.width=width;
        this.height=height;
    }

    setScale(scale){
        scale=Number(scale);
        if(!Number.isFinite(scale)||scale<=0)scale=1;

        /*
         * Preserve the exact center while resizing.
         */
        if(this.scale===scale)return;
        const x=this.x,y=this.y;

        this.scale=scale;
        this.updateSize();

        this.x=x;
        this.y=y;
    }

    draw(){
        this.prepareFrame?.();
        if(this.pendingPresentation||this.deleted||!this.visible||!this.image||this.opacity<=0||this.effects.ghost>=100)return;

        if(!this.loaded&&this.image.naturalWidth>0){
            this.loaded=true;
            this.updateSize();
        }

        if(!this.loaded)return;
        if(ENGINE.camera.offscreenCulling&&!spriteInCameraView(this)){ENGINE.renderStats.culled++;return;}

        const effect=applySpriteEffects(this);
        if(!effect)return;

        const s=isCanvasSprite(this)?ENGINE.baseUnitScale:ENGINE.unitScale;
        ENGINE.renderStats.drawn++;

        ctx.save();
        ctx.globalAlpha=clamp(Number(this.opacity)||0,0,1)*(1-effect.ghost/100);

        /*
         * x/y are the exact visual center of the costume.
         * The costume expands equally in every direction.
         */
        ctx.translate(
            isCanvasSprite(this)?spriteCanvasPosition(this).x*s:(this.x-ENGINE.camera.x)*s+canvas.width/2,
            isCanvasSprite(this)?spriteCanvasPosition(this).y*s:-(this.y-ENGINE.camera.y)*s+canvas.height/2
        );

        ctx.rotate(this.rotation*Math.PI/180);
        ctx.scale(this.flipX,this.flipY);

        ctx.drawImage(
            effect.source,
            -this.width*s/2,
            -this.height*s/2,
            this.width*s,
            this.height*s
        );

        ctx.restore();
    }
}


/* BROADCASTS */

function createScriptContext(clone=null){
    return{
        ended:false,runId:ENGINE.runId,
        clone:clone||null,
        privateVariables:clone?.privateVariables||Object.create(null)
    };
}

function registerBroadcast(message,blocks){
    const key=String(resolveValue(message)),script={
        blocks:Array.isArray(blocks)?blocks:[],
        registered:true
    };

    ENGINE.broadcasts[key]??=[];
    ENGINE.absorbBlocks(script.blocks);
    ENGINE.broadcasts[key].push(script);

    return script;
}

// All matching listeners start independently. There is no default script cap.
function launchScript(blocks,context){
    if(!contextActive(context))return Promise.resolve();
    ENGINE.activeScripts.add(context);
    return executeBlocks(blocks,context).finally(()=>ENGINE.activeScripts.delete(context));
}
function broadcastMessage(message){
    const key=String(resolveValue(message));
    if(ENGINE.suppressBroadcasts)return [];
    return (ENGINE.broadcasts[key]||[]).slice().map(({blocks},index)=>{
        const context=createScriptContext();
        context.scriptName="Broadcast "+key+" ["+(index+1)+"]";
        context.group=key;
        return launchScript(blocks,context);
    });
}
async function broadcastAndWaitMessage(message){await Promise.all(broadcastMessage(message));}
function cancelScripts(group){
    for(const c of ENGINE.activeScripts)if(c.group===group)c.ended=true;
    releaseInactiveWaiters();
    for(const request of ENGINE.requests)if(!contextActive(request.c))request.controller.abort();
}

/* EXECUTION */

const loopTypes=new Set(["repeat","forever","while","repeatUntil"]);
const commandLists=new Set(["blocks","thenBlocks","elseBlocks"]);
function validateBlocks(blocks){
    const errors=[],visiting=new WeakSet(),done=new WeakSet();
    const pending=[{value:blocks,path:"blocks",commandList:true}];
    while(pending.length){
        const item=pending.pop(),v=item.value;
        if(item.exit){visiting.delete(v);done.add(v);continue;}
        if(item.commandList&&!Array.isArray(v)){errors.push(item.path+": expected a block array");continue;}
        if(item.command&&(!v||typeof v!=="object"||Array.isArray(v)||typeof v.type!=="string")){
            errors.push(item.path+": expected a command block");continue;
        }
        if(!v||typeof v!=="object")continue;
        if(visiting.has(v)){errors.push(item.path+": cyclic block/reporter tree");continue;}
        if(item.command&&!ENGINE.blocks[v.type]?.execute&&!loopTypes.has(v.type)&&!["if","endScript","breakLoop","continueLoop"].includes(v.type))errors.push(item.path+": unknown command "+v.type);
        if(v.type==="operator"&&!ENGINE.blocks[v.operator]?.reporter&&typeof v.evaluate!=="function")errors.push(item.path+": unknown reporter "+v.operator);
        if(done.has(v))continue;
        visiting.add(v);pending.push({...item,exit:true});
        if(Array.isArray(v)){
            for(let i=v.length-1;i>=0;i--)pending.push({value:v[i],path:item.path+"["+i+"]",command:item.commandList});
        }else{
            if(item.command&&loopTypes.has(v.type)&&!Array.isArray(v.blocks))errors.push(item.path+".blocks: expected a block array");
            if(item.command&&v.type==="if"&&(!Array.isArray(v.thenBlocks)||!Array.isArray(v.elseBlocks)))errors.push(item.path+": expected thenBlocks and elseBlocks arrays");
            for(const [key,value] of Object.entries(v))if(key!=="script")pending.push({value,path:item.path+"."+key,commandList:item.command&&commandLists.has(key)});
        }
    }
    return errors;
}
async function executeBlock(block,context=createScriptContext()){
    return executeBlocks([block],context);
}
async function executeBlocks(blocks,context=createScriptContext()){
    const errors=validateBlocks(blocks);
    if(errors.length){reportRuntimeError(new Error(errors.join("\n")),null,context);context.ended=true;return;}
    // Explicit frames keep deeply nested control blocks off the JavaScript call stack.
    const stack=[{blocks,index:0}],previousStack=context.stack,previousScope=context.functionScope;
    context.stack=stack;
    let block;
    try{
        while(stack.length&&contextActive(context)){
            const top=stack.at(-1);
            if(top.loop){
                block=top.loop;
                if(top.started&&!top.warp){await frame(context);if(!contextActive(context))break;}
                await executionTurn(context);
                if(!contextActive(context))break;
                const again=block.type==="repeat"?top.remaining-->0:
                    block.type==="forever"?true:
                    block.type==="while"?Boolean(resolveValue(block.condition,context)):!resolveValue(block.condition,context);
                if(!again){stack.pop();continue;}
                top.started=true;
                if(!block.blocks.length&&ENGINE.paused){ENGINE.stepBudget=0;context.stepping=false;}
                stack.push({blocks:block.blocks,index:0,owner:block,warp:top.warp});
                continue;
            }
            if(top.index>=top.blocks.length){
                stack.pop();
                if(top.functionCall){context.functionResult=top.scope.result;context.functionScope=top.callerScope;}
                continue;
            }
            block=top.blocks[top.index];
            await executionTurn(context);
            if(!contextActive(context))break;
            top.index++;
            context.lastBlock=block;ENGINE.lastBlock=block;ENGINE.executedBlocks++;
            const container=loopTypes.has(block.type)||block.type==="if"||block.type==="broadcastScript"||block.type==="withoutScreenRefresh";
            if(ENGINE.paused&&!container){
                context.stepping=true;ENGINE.stepContext=context;ENGINE.stepBudget=0;
            }
            if(loopTypes.has(block.type)){
                const n=block.type==="repeat"?Number(resolveValue(block.times,context)):0;
                if(block.type==="repeat"&&!Number.isFinite(n))throw new Error("repeat count must be finite; use forever() for an infinite loop");
                stack.push({loop:block,remaining:Math.max(0,Math.floor(n)),started:false,warp:top.warp});
            }else if(block.type==="if"){
                stack.push({blocks:resolveValue(block.condition,context)?block.thenBlocks:block.elseBlocks,index:0,owner:block,warp:top.warp});
            }else if(block.type==="broadcastScript"||block.type==="withoutScreenRefresh"){
                stack.push({blocks:block.blocks,index:0,owner:block,warp:top.warp||block.type==="withoutScreenRefresh"});
            }else if(block.type==="callFunction"){
                const name=String(resolveValue(block.name,context)),definition=ENGINE.functions?.get(name);
                if(!definition)throw new Error("Unknown custom block: "+name);
                const args=(block._args||[]).map(value=>resolveValue(value,context));
                if(args.length!==definition.parameters.length)throw new Error(name+": expected "+definition.parameters.length+" arguments, got "+args.length);
                const scope={values:Object.create(null),result:""};
                definition.parameters.forEach((name,i)=>scope.values[name]=args[i]);
                stack.push({blocks:definition.blocks,index:0,owner:block,functionCall:true,scope,callerScope:context.functionScope,warp:top.warp});
                context.functionScope=scope;
            }else if(block.type==="returnFunction"){
                let i=stack.length-1;while(i>=0&&!stack[i].functionCall)i--;
                if(i<0)throw new Error("returnFunction used outside a custom block");
                stack[i].scope.result=resolveValue(block.value,context);stack.length=i+1;stack[i].index=stack[i].blocks.length;
            }else if(block.type==="endScript")context.ended=true;
            else if(block.type==="breakLoop"||block.type==="continueLoop"){
                let i=stack.length-1;while(i>=0&&!stack[i].loop&&!stack[i].functionCall)i--;
                if(i<0||stack[i].functionCall)throw new Error(block.type+" used outside a loop");
                stack.length=i+(block.type==="continueLoop"?1:0);
            }else{
                const handler=ENGINE.blocks[block.type]?.execute;
                if(!handler)throw new Error("Unknown block type: "+block.type);
                const inCommand=context.inCommand;context.inCommand=true;
                const previousSetup=ENGINE.spriteSetupContext;
                let result;
                try{
                    ENGINE.spriteSetupContext=context;
                    result=handler(block,context);
                }finally{ENGINE.spriteSetupContext=previousSetup;}
                try{await result;}finally{context.inCommand=inCommand;}
            }
            if(!container){context.stepping=false;context.debugClock=0;}
        }
    }catch(error){reportRuntimeError(error,block,context);context.ended=true;}
    finally{if(!previousStack)publishPreparedSprites(context);context.stepping=false;context.stack=previousStack;context.functionScope=previousScope;}
}


/* CONTROL */

registerBlock("repeat",async(b,c)=>{
    const n=Math.max(0,Math.floor(Number(resolveValue(b.times,c))||0));

    for(let i=0;i<n&&contextActive(c);i++){
        await executionTurn(c);
        if(contextActive(c))await executeBlocks(b.blocks,c);
        await frame(c);
    }
});

registerBlock("forever",async(b,c)=>{
    while(contextActive(c)){
        await executeBlocks(b.blocks,c);
        await frame(c);
    }
});

registerBlock("if",async(b,c)=>{
    await executeBlocks(
        resolveValue(b.condition,c)?b.thenBlocks:b.elseBlocks,
        c
    );
});

async function conditionalLoop(b,c,test,yieldFn){
    while(contextActive(c)&&test(b,c)){
        await executeBlocks(b.blocks,c);
        await yieldFn(c);
    }
}

registerBlock("repeatUntil",(b,c)=>
    conditionalLoop(b,c,(b,c)=>!resolveValue(b.condition,c),frame)
);

registerBlock("while",(b,c)=>
    conditionalLoop(b,c,(b,c)=>!!resolveValue(b.condition,c),frame)
);

registerBlock("wait",async(b,c)=>
    runtimeWait(Math.max(0,Number(resolveValue(b.time,c))||0)*1000,c)
);

registerBlock("waitUntil",async(b,c)=>{
    while(contextActive(c)&&!resolveValue(b.condition,c)){
        if(c.stepping){c.stepping=false;ENGINE.stepContext=null;}
        await runtimeWait(0,c,true);
        await executionTurn(c);
    }
});

registerBlock("broadcast",(b,c)=>
    broadcastMessage(resolveValue(b.message,c))
);

registerBlock("broadcastWait",(b,c)=>
    broadcastAndWaitMessage(resolveValue(b.message,c))
);

registerBlock("broadcastScript",(b,c)=>
    executeBlocks(b.blocks,c)
);


/* PROGRAM */

const START_DELAY=200;

async function executeProgram(startBroadcast=null){
    compactProgram();
    const c=createScriptContext();
    if(startBroadcast!==null&&!ENGINE.broadcasts[startBroadcast]?.length){reportRuntimeError(new Error("No listeners for starting broadcast: "+startBroadcast),null,c);return;}
    ENGINE.functions=new Map();
    for(const block of ENGINE.program)if(block.type==="defineFunction"){
        if(typeof block.name!=="string"||!block.name.trim()||!Array.isArray(block.parameters)||block.parameters.some(p=>typeof p!=="string"||!p.trim())||new Set(block.parameters).size!==block.parameters.length){reportRuntimeError(new Error("Custom block names and unique parameter names must be literal text"),block,c);return;}
        if(ENGINE.functions.has(block.name)){reportRuntimeError(new Error("Duplicate custom block: "+block.name),block,c);return;}
        ENGINE.functions.set(block.name,block);
    }
    ENGINE.scripts=ENGINE.program.filter(block=>block.type!=="defineFunction");
    ENGINE.suppressBroadcasts=startBroadcast!==null;

    try{
        c.scriptName="Main program";
        const tasks=ENGINE.scripts.length?[launchScript(ENGINE.scripts,c)]:[];
        for(const [index,blocks] of ENGINE.startScripts.entries()){
            const context=createScriptContext();context.scriptName="When start "+(index+1);
            tasks.push(launchScript(blocks,context));
        }
        await Promise.all(tasks);
        if(contextActive(c)&&startBroadcast!==null){ENGINE.suppressBroadcasts=false;if(!ENGINE.errors.length)broadcastMessage(startBroadcast);}
    }catch(e){
        console.error("Main program error:",e)
    }
}

async function runScripts(){
    await delay(START_DELAY);
    if(ENGINE.running&&ENGINE.runId===0)await startRuntime({broadcast:new URLSearchParams(window.location?.search??"").get("startBroadcast")});
}


/* CANVAS */

function setCanvasDimensions(width,height){
    width=Number(width);height=Number(height);
    if(!Number.isFinite(width)||!Number.isFinite(height)||width<=0||height<=0)throw new Error("Canvas dimensions must be positive finite numbers");
    ENGINE.width=width;ENGINE.height=height;resizeGame();
}
function resizeGame(){
    const bounds=(canvas.parentElement??canvas).getBoundingClientRect();
    if(!Number.isFinite(bounds.width)||!Number.isFinite(bounds.height)||bounds.width<=0||bounds.height<=0)return;
    const fit=bounds.height/ENGINE.height;
    const w=bounds.width,h=bounds.height;
    const viewportWidth=w/fit;
    canvas.style.width=w+"px";canvas.style.height=h+"px";
    ENGINE.mobile=bounds.width<700;
    // Optional supersampling increases raster detail without changing stage geometry.
    const deviceRatio=Number.isFinite(window.devicePixelRatio)&&window.devicePixelRatio>0?window.devicePixelRatio:1;
    const requestedScale=Number(canvas.dataset?.renderScale??1);
    const renderScale=Number.isFinite(requestedScale)&&requestedScale>0?requestedScale:1;
    const maxPixelRatio=Number(canvas.dataset?.maxPixelRatio)||Infinity;
    const pixelRatio=Math.min(deviceRatio*renderScale,maxPixelRatio);
    ENGINE.pixelRatio=pixelRatio;ENGINE.displayWidth=w;ENGINE.displayHeight=h;ENGINE.displayScale=fit;
    // Logical units determine layout, never raster resolution. Render directly
    // at display/device resolution to avoid a coarse stage-sized intermediate.
    const pw=Math.ceil(w*pixelRatio),ph=Math.ceil(h*pixelRatio);
    if(canvas.width!==pw||canvas.height!==ph){canvas.width=pw;canvas.height=ph;}
    ENGINE.baseViewWidth=viewportWidth;ENGINE.baseViewHeight=ENGINE.height;ENGINE.baseUnitScale=fit*pixelRatio;
    updateCamera();applyRenderSettings();
    if(typeof refreshMousePosition==="function")refreshMousePosition();
    ENGINE.centerX=ENGINE.centerY=0;
}

function requestResize(){
    if(ENGINE.resizeFrame)return;

    ENGINE.resizeFrame=requestAnimationFrame(()=>{
        ENGINE.resizeFrame=null;
        resizeGame();
    });
}

function drawBackground(){
    ctx.globalAlpha=1;ctx.fillStyle=ENGINE.background;ctx.fillRect(0,0,canvas.width,canvas.height);
    const image=ENGINE.backgroundImage;
    if(!ENGINE.backgroundLoaded||!image)return;
    const unit=ENGINE.unitScale,width=ENGINE.width*(Number(ENGINE.backgroundScale)||1);
    const height=width*image.naturalHeight/image.naturalWidth;
    const x=canvas.width/2-ENGINE.camera.x*unit-width*unit/2;
    const y=canvas.height/2+ENGINE.camera.y*unit-height*unit/2;
    if(x+width*unit<0||x>canvas.width||y+height*unit<0||y>canvas.height)return;
    const effect=applyCanvasEffects();if(!effect)return;
    ctx.globalAlpha=1-effect.ghost/100;
    ctx.drawImage(effect.source,x,y,width*unit,height*unit);
}

function updateSpriteOrder(){
    if(!ENGINE.spriteOrderDirty)return;

    ENGINE.spriteOrder=getAllSprites().filter(s=>!s.deleted);

    ENGINE.spriteOrder.sort((a,b)=>
        a.layer-b.layer||
        a.isClone-b.isClone||
        a.cloneId-b.cloneId
    );

    ENGINE.spriteOrderDirty=false;
}

function render(){
    for(const sprite of Object.values(ENGINE.sprites))sprite.prepareFrame?.();
    for(const sprite of ENGINE.clones)if(!sprite.deleted)sprite.prepareFrame?.();
    updateCamera();
    ENGINE.renderStats.drawn=0;ENGINE.renderStats.culled=0;
    applyRenderSettings();
    ctx.clearRect(0,0,canvas.width,canvas.height);
    ctx.globalAlpha=1;

    // Rendering and screen anchors must share the actual visible box. Without
    // this clip, oversized backdrops draw past the declared box and make its
    // apparent black border disagree with the edge used for HUD positioning.
    const area=stageVisibleArea(),scale=ENGINE.baseUnitScale;
    ctx.save();ctx.beginPath();ctx.rect(area.left*scale,0,area.width*scale,area.height*scale);ctx.clip();
    try{
        drawBackground();updateSpriteOrder();
        ENGINE.spriteOrder.forEach(sprite=>sprite.draw());
        ctx.globalAlpha=1;ENGINE.renderUI?.();
    }finally{ctx.restore();ctx.globalAlpha=1;}
}

Object.assign(ENGINE,{runId:0,paused:false,clock:0,frameNumber:0,stepBudget:0,executedBlocks:0,lastBlock:null,errors:[],waiters:new Set(),budgetStarted:0,budgetBlocks:0,loopHandle:null,maxClones:Infinity,activeScripts:new Set(),requests:new Set(),requestTimeout:30000,budgetLimit:500,budgetMs:6,stepContext:null,pixelCrisp:true,gifAutoPlay:true,animationClock:0,animationEpoch:0});
// Shared decoded images avoid repeated loading for sprites and clones.
const imageAssets=new Map();
function loadImageAsset(path){
    if(imageAssets.has(path)){const asset=imageAssets.get(path);imageAssets.delete(path);imageAssets.set(path,asset);return asset;}
    const image=new Image();
    try{
        const url=new URL(path,window.location.href);
        if(/^https?:$/.test(url.protocol)&&url.origin!==window.location.origin)image.crossOrigin="anonymous";
    }catch{}
    const imageReady=new Promise((resolve,reject)=>{image.onload=()=>resolve(image);image.onerror=()=>{if(imageAssets.get(path)?.image===image)imageAssets.delete(path);reject(new Error('Could not load image: '+path));};});
    const asset={image,ready:null};
    asset.ready=imageReady.then(async()=>{await prepareImageAnimation(asset,path);return image;});
    imageAssets.set(path,asset);image.src=path;
    while(imageAssets.size>128)imageAssets.delete(imageAssets.keys().next().value);
    return asset;
}
async function preloadAssets(paths){
    const queue=[...new Set(paths)].filter(path=>typeof path==='string'&&path),results=[];
    let index=0;
    await Promise.all(Array.from({length:Math.min(4,queue.length)},async()=>{while(index<queue.length){const path=queue[index++];try{await loadImageAsset(path).ready;results.push({path,loaded:true});}catch(error){results.push({path,loaded:false,error:error.message});}}}));
    return results;
}
function contextActive(c){return ENGINE.running&&!c?.ended&&(c?.runId===undefined||c.runId===ENGINE.runId)&&!c?.clone?.deleted;}
function runtimeClock(c){return ENGINE.paused?Math.max(ENGINE.clock,c?.debugClock||0):ENGINE.clock;}
function releaseInactiveWaiters(){
    for(const waiter of ENGINE.waiters)if(!contextActive(waiter.c)){ENGINE.waiters.delete(waiter);waiter.resolve();}
}
function publishPreparedSprites(context){
    for(const sprite of context?.pendingSprites??[]){
        if(sprite.pendingPresentation===context)sprite.pendingPresentation=null;
    }
    context?.pendingSprites?.clear();
}
function runtimeWait(ms,c,nextFrame=false,budgetYield=false){
    if(!contextActive(c))return Promise.resolve();
    if(!budgetYield)publishPreparedSprites(c);
    if(c?.stepping){c.debugClock=runtimeClock(c)+Math.max(0,ms);return Promise.resolve();}
    return new Promise(resolve=>ENGINE.waiters.add({resolve,c,deadline:runtimeClock(c)+Math.max(0,ms),frame:ENGINE.frameNumber+(nextFrame?1:0),gate:false,command:!!c?.inCommand}));
}
async function executionTurn(c){
    while(contextActive(c)){
        if(ENGINE.paused&&!c?.stepping&&(ENGINE.stepBudget===0||(ENGINE.stepContext&&ENGINE.stepContext!==c))){
            await new Promise(resolve=>ENGINE.waiters.add({resolve,c,gate:true}));
            continue;
        }
        if(ENGINE.paused){ENGINE.stepContext??=c;return;}
        if(ENGINE.budgetBlocks<ENGINE.budgetLimit&&performance.now()-ENGINE.budgetStarted<ENGINE.budgetMs){
            ENGINE.budgetBlocks++;return;
        }
        // Recheck after waking: thousands of ready scripts must share the next budget.
        await runtimeWait(0,c,true,true);
    }
}
// Fetch and JSON decoding share one abortable deadline; Stop cancels in-flight work.
async function runtimeFetchJson(url,options={},c=createScriptContext(),timeoutMs=ENGINE.requestTimeout){
    c??=createScriptContext();
    const controller=new AbortController(),request={controller,c};
    ENGINE.requests.add(request);
    const timeout=Number.isFinite(timeoutMs)&&timeoutMs>0?setTimeout(()=>controller.abort(),timeoutMs):null;
    try{
        const response=await fetch(url,{...options,signal:controller.signal});
        if(!response.ok)throw new Error("HTTP "+response.status);
        const value=await response.json();
        if(controller.signal.aborted||!contextActive(c))throw new Error("Request cancelled");
        return value;
    }finally{if(timeout!==null)clearTimeout(timeout);ENGINE.requests.delete(request);}
}

function reportRuntimeError(error,block,c){
    const entry={message:error?.message||String(error),blockId:block?._id,blockType:block?.type,script:c?.scriptName||'Main program',cloneId:c?.clone?.cloneId??null,path:c?.stack?.map(f=>f.owner?._id??f.loop?._id).filter(id=>id!==undefined)||[]};
    ENGINE.errors.push(entry);if(ENGINE.errors.length>100)ENGINE.errors.shift();
    window.dispatchEvent(new CustomEvent('mlgame-error',{detail:entry}));console.error(entry.script+': '+entry.message);
}
function stopRuntime(){
    ENGINE.running=false;ENGINE.paused=false;ENGINE.stepBudget=0;ENGINE.runId++;if(ENGINE.audioPaused){ENGINE.audioPaused=false;ENGINE.audioContext?.resume().catch(()=>{});}
    for(const c of ENGINE.activeScripts)c.ended=true;ENGINE.activeScripts.clear();
    for(const request of ENGINE.requests)request.controller.abort();
    for(const waiter of ENGINE.waiters)waiter.resolve();ENGINE.waiters.clear();ENGINE.stepContext=null;
    ENGINE.audioPending.length=0;for(const sound of Object.values(ENGINE.sounds))for(const instance of [...(sound.instances||[])])stopSoundInstance(instance);
    window.dispatchEvent(new CustomEvent('mlgame-state',{detail:'stopped'}));
}
function resetRuntime(){
    if(typeof ML_UI!=='undefined'){uiClearElements();ML_UI.nextId=1;}
    if(typeof SENSING!=='undefined'){SENSING.keys={};SENSING.leftClick=false;SENSING.rightClick=false;}
    ENGINE.suppressBroadcasts=false;ENGINE.variables=Object.create(null);ENGINE.lists=Object.create(null);ENGINE.sprites=Object.create(null);ENGINE.clones=[];ENGINE.sounds=Object.create(null);ENGINE.spriteOrder=[];ENGINE.spriteOrderDirty=true;ENGINE.cloneId=0;
    ENGINE.background='#000000';ENGINE.backgroundImage=null;ENGINE.backgroundLoaded=false;ENGINE.backgroundScale=1;ENGINE.backgroundCostume='';ENGINE.backgroundEffects={brightness:0,ghost:0,color:0};ENGINE.backgroundEffectCacheKey=null;setCanvasDimensions(540,360);resetCamera();
}
async function startRuntime(options={}){
    const requestRun=ENGINE.runId;
    try{await ENGINE.programReady;}catch(error){reportRuntimeError(error);return;}
    if(requestRun!==ENGINE.runId)return;
    await loadCameraConfig();
    if(requestRun!==ENGINE.runId)return;
    stopRuntime();resetRuntime();ENGINE.running=true;ENGINE.clock=0;ENGINE.animationClock=0;ENGINE.animationEpoch++;ENGINE.executedBlocks=0;ENGINE.errors=[];ENGINE.lastBlock=null;ENGINE.lastTime=0;ENGINE.budgetStarted=performance.now();ENGINE.budgetBlocks=0;
    if(ENGINE.loopHandle===null)ENGINE.loopHandle=requestRuntimeFrame(gameLoop);
    window.dispatchEvent(new CustomEvent('mlgame-state',{detail:'running'}));return executeProgram(options.broadcast==null?null:String(options.broadcast));
}
function pauseRuntime(){if(ENGINE.running){ENGINE.paused=true;if(ENGINE.audioContext?.state==='running'){ENGINE.audioPaused=true;ENGINE.audioContext.suspend().catch(error=>console.warn('Could not pause audio:',error));}window.dispatchEvent(new CustomEvent('mlgame-state',{detail:'paused'}));}}
function resumeRuntime(){if(ENGINE.running){ENGINE.paused=false;if(ENGINE.audioPaused){ENGINE.audioPaused=false;ENGINE.audioContext?.resume().catch(error=>console.warn('Could not resume audio:',error));}ENGINE.stepBudget=0;ENGINE.stepContext=null;for(const c of ENGINE.activeScripts)c.debugClock=0;window.dispatchEvent(new CustomEvent('mlgame-state',{detail:'running'}));}}
function stepRuntime(){
    if(!ENGINE.running)return;
    pauseRuntime();ENGINE.stepBudget=1;ENGINE.stepContext=null;
    const waiting=[...ENGINE.waiters].find(w=>!w.gate&&contextActive(w.c)&&w.c);
    if(waiting){
        ENGINE.stepContext=waiting.c;
        if(waiting.command){
            waiting.c.stepping=true;ENGINE.stepBudget=0;
            waiting.c.debugClock=Math.max(runtimeClock(waiting.c),waiting.deadline);
        }
        ENGINE.waiters.delete(waiting);waiting.resolve();
    }
}

function gameLoop(timestamp){
    ENGINE.loopHandle=null;
    // Throttle simulation together with drawing; skipped callbacks do no sprite work.
    const targetFps=Number(canvas.dataset?.targetFps);
    const frameInterval=targetFps>0?1000/targetFps:0;
    if(frameInterval&&ENGINE.lastTime&&timestamp-ENGINE.lastTime<frameInterval-1){
        if(ENGINE.running)ENGINE.loopHandle=requestRuntimeFrame(gameLoop);
        return;
    }
    if(!ENGINE.lastTime)ENGINE.lastTime=timestamp;
    const dt=Math.min(100,Math.max(0,timestamp-ENGINE.lastTime));ENGINE.lastTime=timestamp;
    if(ENGINE.running&&!ENGINE.paused){ENGINE.clock+=dt;ENGINE.animationClock+=dt;}
    ENGINE.deltaTime=ENGINE.running&&!ENGINE.paused?dt/1000:0;
    ENGINE.frameNumber++;ENGINE.budgetStarted=performance.now();ENGINE.budgetBlocks=0;
    for(const waiter of ENGINE.waiters){if(!contextActive(waiter.c)||(waiter.gate?(!ENGINE.paused||ENGINE.stepBudget>0):ENGINE.running&&!ENGINE.paused&&runtimeClock(waiter.c)>=waiter.deadline&&ENGINE.frameNumber>=waiter.frame)){ENGINE.waiters.delete(waiter);waiter.resolve();}}
    // Timers round fractional milliseconds; allow the same 1 ms tolerance as
    // simulation so a 16 ms callback does not accidentally halve 60 FPS.
    const renderInterval=frameInterval?Math.min(ENGINE.frameInterval,frameInterval)-1:ENGINE.frameInterval;
    if(timestamp-ENGINE.lastRender>=renderInterval){
        ENGINE.lastRender=timestamp;const drawStarted=performance.now();render();
        ENGINE.lastDrawMs=performance.now()-drawStarted;
    }
    if(ENGINE.running)ENGINE.loopHandle=requestRuntimeFrame(gameLoop);
}

/* EVENTS */

window.addEventListener("resize",requestResize);
if(typeof ResizeObserver!=="undefined"){
    ENGINE.viewportObserver=new ResizeObserver(requestResize);
    ENGINE.viewportObserver.observe(canvas.parentElement??canvas);
}

window.addEventListener("load",()=>{
    ENGINE.resizeCanvas=document.createElement("canvas");
    resizeGame();
    initAudio();
    runScripts();
    ENGINE.lastRender=performance.now();
    if(ENGINE.loopHandle===null)ENGINE.loopHandle=requestRuntimeFrame(gameLoop);
});


/* PUBLIC API */

window.MLGame={
    ENGINE,canvas,ctx,
    broadcast:broadcastMessage,
    broadcastAndWait:broadcastAndWaitMessage,
    registerBlock,registerReporter,createBlock,createReporter,
    executeBlock,executeBlocks,createScriptContext,
    resolveValue,resolveSpriteName,getContextSprite,
    getSprites,getAllSprites,
    startAtBroadcast:message=>startRuntime({broadcast:String(message)}),start:startRuntime,restart:startRuntime,stop:stopRuntime,pause:pauseRuntime,resume:resumeRuntime,step:stepRuntime,
    reportError:reportRuntimeError,contextActive,runtimeWait,preloadAssets,validateBlocks,cancelScripts,
    configure:options=>configureRuntime(options),
    inspect:()=>({running:ENGINE.running,paused:ENGINE.paused,executedBlocks:ENGINE.executedBlocks,blockId:ENGINE.lastBlock?._id,blockType:ENGINE.lastBlock?.type,variables:{...ENGINE.variables},sprites:Object.keys(ENGINE.sprites),clones:ENGINE.clones.length,activeScripts:ENGINE.activeScripts.size,camera:{x:ENGINE.camera.x,y:ENGINE.camera.y,zoom:ENGINE.camera.zoom},render:{...ENGINE.renderStats},waiters:ENGINE.waiters.size,errors:ENGINE.errors.slice()})
};

/* New public blocks: one definition supplies runtime construction + editor metadata. */
function defineJScratchBlock(definition,execute){
    const d=JScratchBlockAPI.normalize(definition);
    if(typeof execute!=="function")throw new Error("A block needs an execution handler");
    if(d.name in window||ENGINE.blocks[d.name])throw new Error("Block already exists: "+d.name);
    const constructor=(...args)=>{
        const data={};
        for(const [index,param] of d.params.entries())data[param.name]=args[index]===undefined?param.default:args[index];
        if(d.kind==="reporter")return createReporter(d.name,data);
        if(d.variadic)data._args=args.slice(d.params.length);
        if(d.kind==="container"){data.blocks=args.slice(d.params.length);ENGINE.absorbBlocks(data.blocks);}
        return ENGINE.recordBlock(createBlock(d.name,data));
    };
    if(d.kind==="reporter")registerReporter(d.name,execute);else registerBlock(d.name,execute);
    window[d.name]=constructor;
    return constructor;
}
