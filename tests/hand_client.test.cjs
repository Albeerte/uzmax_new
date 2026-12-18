const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const {test} = require('node:test');
const html = fs.readFileSync(path.join(__dirname,'../uzmax_server/static/index.html'),'utf8');
const between=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b));
function fixture(fetch){
  const context=vm.createContext({fetch,console,setTimeout,clearTimeout,
    document:{getElementById(){return {textContent:''};}},addLog(){},setHandVisual(){},
  });
  vm.runInContext(`let srvTimers={},handMotionGeneration=0;function clearAutoHome(){}
    ${between('async function handControl(', 'function clearAutoHome(')}
    ${between('async function runGestureSteps(', 'async function gesture(')}`,context);
  return context;
}
test('STOP prevents queued gesture commands even when the operator arms again',async()=>{
  const sent=[]; let release;
  const context=fixture(async(url,opts)=>{
    const body=JSON.parse(opts.body); sent.push(body.command||body.angle);
    if(url==='/api/hand/move' && body.angle===95) return new Promise(resolve=>{release=()=>resolve({json:async()=>({ok:true})});});
    return {json:async()=>({ok:true,response:'OK:'+body.command})};
  });
  const run=vm.runInContext(`runGestureSteps([
    {e:'/api/hand/move',b:{angle:95}}, {wait:1}, {e:'/api/hand/move',b:{angle:100}}
  ],'test')`,context);
  await new Promise(resolve=>setImmediate(resolve));
  await vm.runInContext("handControl('HAND ESTOP')",context);
  await vm.runInContext("handControl('HAND ARM')",context);
  release();
  assert.equal(await run,false);
  assert.deepEqual(sent,[95,'HAND ESTOP','HAND ARM']);
});
test('a rejected firmware command ends the gesture',async()=>{
  let count=0;
  const context=fixture(async()=>{count++;return {json:async()=>({ok:false})};});
  assert.equal(await vm.runInContext(`runGestureSteps([{e:'x',b:{}},{e:'x',b:{}}],'test')`,context),false);
  assert.equal(count,1);
});
