// Measures JS frame production, not the physical LCD's scanout rate.
(() => {
    const params=new URLSearchParams(location.search);
    if(params.get('stats')==='0'||(params.get('stats')!=='1'&&canvas.dataset.showStats!=='true'))return;
    const counter=document.createElement('output');
    counter.id='tea-performance';
    counter.style.cssText='position:fixed;left:4px;bottom:2px;z-index:9998;padding:1px 3px;background:#10282ccc;color:#eef7ed;font:9px monospace;pointer-events:none';
    counter.textContent='Measuring JS frames…';
    document.body.appendChild(counter);
    let previous=ENGINE.frameNumber,started=performance.now();
    setInterval(()=>{
        const now=performance.now(),fps=(ENGINE.frameNumber-previous)*1000/(now-started);
        counter.textContent=`JS ${fps.toFixed(0)} fps · draw ${(ENGINE.lastDrawMs||0).toFixed(1)} ms`;
        previous=ENGINE.frameNumber;started=now;
    },1000);
})();
