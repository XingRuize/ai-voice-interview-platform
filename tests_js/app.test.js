const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {beforeEach, afterEach, describe, test} = require('node:test');
const assert = require('node:assert/strict');


const APP_PATH = path.join(__dirname, '..', 'public', 'app.js');

class FakeClassList {
  constructor(){this.values=new Set()}
  add(...values){values.forEach(value=>this.values.add(value))}
  remove(...values){values.forEach(value=>this.values.delete(value))}
  contains(value){return this.values.has(value)}
}

class FakeElement {
  constructor(id=''){
    this.id=id;this.textContent='';this.innerHTML='';this.className='';this.value='';
    this.checked=false;this.disabled=false;this.hidden=false;this.dataset={};
    this.classList=new FakeClassList();this.scrollTop=0;this.scrollHeight=100;
    this.currentTime=0;this.onclick=null;this.onplay=null;this.onended=null;this.onerror=null;
  }
  focus(){this.focused=true}
  play(){this.onplay?.();return Promise.resolve()}
  pause(){this.paused=true}
}

class FakeMediaRecorder {
  static isTypeSupported(){return true}
  constructor(stream,options={}){this.stream=stream;this.mimeType=options.mimeType||'audio/webm';this.state='inactive'}
  start(){this.state='recording'}
  stop(){this.state='inactive';this.onstop?.()}
}

function response(body,status=200,headers={}){
  return {
    ok:status>=200&&status<300,
    status,
    text:async()=>typeof body==='string'?body:JSON.stringify(body),
    headers:{get:name=>headers[name]||headers[name.toLowerCase()]||null},
  };
}

function buildContext(){
  const elements=new Map();
  const element=id=>{
    if(!elements.has(id))elements.set(id,new FakeElement(id));
    return elements.get(id);
  };
  const storage=new Map();
  const stream={active:true,getTracks:()=>[{stop(){this.stopped=true}}]};
  class FakeAudioContext {
    constructor(){this.state='running'}
    resume(){this.state='running';return Promise.resolve()}
    createMediaStreamSource(){return {connect(){},disconnect(){}}}
    createAnalyser(){return {fftSize:0,getByteTimeDomainData(samples){samples.fill(128)}}}
  }
  class FakeAudio extends FakeElement {constructor(src){super('audio');this.src=src}}
  const document={
    querySelector:selector=>element(selector),
    querySelectorAll:()=>[],
  };
  const context={
    console, document, location:{protocol:'file:',search:''},
    navigator:{mediaDevices:{getUserMedia:async()=>stream}},
    window:{AudioContext:FakeAudioContext,webkitAudioContext:FakeAudioContext},
    Audio:FakeAudio, MediaRecorder:FakeMediaRecorder,
    localStorage:{
      getItem:key=>storage.has(key)?storage.get(key):null,
      setItem:(key,value)=>storage.set(key,String(value)),
      removeItem:key=>storage.delete(key),
    },
    fetch:async()=>response({ok:true}),
    Headers,AbortController,Blob,URLSearchParams,Uint8Array,
    btoa,atob,unescape,encodeURIComponent,decodeURIComponent,
    performance:{now:()=>10000},
    requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{},
    setTimeout,clearTimeout,
    confirm:()=>true,
    crypto:{randomUUID:()=> 'uuid-test'},
  };
  context.globalThis=context;
  context.__elements=elements;
  context.__element=element;
  context.__stream=stream;
  vm.createContext(context);
  const exports = [
    'ApiRequestError','toast','sleep','requestId','api','escapeHtml','checkHealth',
    'releaseMicrophone','home','createDemoSession','setup','createSession','continueSession',
    'requestMicrophone','progress','messagesHtml','renderInterview','setContinuousStatus',
    'discardCurrentRecording','configureContinuousTurn','startContinuousRecording',
    'finishContinuousTurn','toggleContinuousPause','demoAnswerFor','renderDemoInterview',
    'fillDemoAnswer','demoLiveCue','submitDemoAnswer','stopListeningMonitor','playBackchannel',
    'startSemanticRecorder','processSemanticWindow','requestSemanticCue','startListeningMonitor',
    'toggleRecording','uploadAudioWithRetry','uploadRecording','sendPendingRecording','redo',
    'submitAnswer','complete','adminLogin','loadAdmin','renderAdmin','showSession'
  ];
  const source=fs.readFileSync(APP_PATH,'utf8')+`\n;globalThis.__exports={${exports.join(',')},getState:()=>state,setState:(values)=>Object.assign(state,values),setSleep:(fn)=>{sleep=fn}};`;
  vm.runInContext(source,context,{filename:APP_PATH});
  context.location.protocol='http:';
  return context;
}

let ctx,app;
beforeEach(()=>{ctx=buildContext();app=ctx.__exports});
afterEach(()=>{app.releaseMicrophone()});

describe('API and pure helpers',()=>{
  test('request errors, ids, escaping, progress and demo answers',async()=>{
    assert.equal(app.requestId(),'uuid-test');
    assert.equal(app.escapeHtml(`<a x='1'>&"`),'&lt;a x=&#39;1&#39;&gt;&amp;&quot;');
    app.setState({session:{core_index:2,total_core_questions:4}});
    assert.equal(app.progress(),50);
    assert.match(app.demoAnswerFor({is_followup:true}),/反复修改/);
    assert.match(app.demoAnswerFor({id:'unknown'}),/展示流程/);
    const error=new app.ApiRequestError('bad',{status:503,retryable:true});
    assert.equal(error.status,503);assert.equal(error.retryable,true);
    await app.sleep(1);
  });

  test('api handles success, HTTP, network and file mode',async()=>{
    ctx.fetch=async()=>response({value:1,request_id:'r1'},200,{'X-Request-Id':'r1'});
    assert.equal((await app.api('/api/test')).value,1);
    ctx.fetch=async()=>response({error:'server bad',request_id:'r2'},503);
    await assert.rejects(app.api('/api/test'),error=>error.status===503&&error.requestId==='r2');
    ctx.fetch=async()=>{throw new TypeError('Failed to fetch')};
    await assert.rejects(app.api('/api/test'),error=>error.code==='NETWORK'&&error.retryable);
    ctx.location.protocol='file:';
    await assert.rejects(app.api('/api/test'),error=>error.code==='FILE_MODE');
  });

  test('health badge and status elements update',async()=>{
    ctx.fetch=async()=>response({services:{asr:true,tts:true,dialogue:true,dialogue_processor:'gpu'}});
    await app.checkHealth();
    assert.match(ctx.__element('#serviceBadge').textContent,/GPU/);
    app.setContinuousStatus('标题','说明','listening');
    assert.equal(ctx.__element('#continuousStatus').textContent,'标题');
    assert.match(ctx.__element('#liveOrb').className,/listening/);
    app.toast('提示',true);
    assert.equal(ctx.__element('#toast').textContent,'提示');
  });
});

describe('page rendering and session lifecycle',()=>{
  test('home, setup, messages and regular/demo rendering',()=>{
    app.home();assert.match(ctx.__element('#app').innerHTML,/AI语音研究访谈平台/);
    app.setup();assert.match(ctx.__element('#app').innerHTML,/匿名参与者编号/);
    app.setState({session:{
      session_id:'s1',participant_id:'P1',core_index:0,total_core_questions:2,
      completed:false,is_demo:false,responses:[{question_text:'<问题>',corrected_text:'回答'}],
      question:{id:'q1',section:'A',text:'现在的问题',is_followup:false},
    },services:{tts:true}});
    assert.match(app.messagesHtml(),/&lt;问题&gt;/);
    app.renderInterview();assert.match(ctx.__element('#app').innerHTML,/连续语音对话/);
    app.setState({session:{...app.getState().session,is_demo:true},demoCues:[]});
    app.renderDemoInterview();assert.match(ctx.__element('#app').innerHTML,/老师演示模式/);
  });

  test('create demo, create normal and continue sessions',async()=>{
    ctx.fetch=async(url,options)=>response({
      session_id:'s1',participant_id:'P1',core_index:0,total_core_questions:1,
      completed:false,is_demo:String(options?.body||'').includes('"demo":true'),responses:[],
      question:{id:'q1',section:'A',text:'问题'},
    },201);
    await app.createDemoSession();assert.equal(app.getState().session.session_id,'s1');
    app.setup();ctx.__element('#participantId').value='P002';ctx.__element('#consent').checked=true;
    await app.createSession();assert.equal(ctx.localStorage.getItem('activeInterviewSession'),'s1');
    ctx.localStorage.setItem('activeInterviewSession','s1');
    await app.continueSession();assert.equal(app.getState().continuousMode,true);
  });

  test('completion and admin pages render',async()=>{
    app.setState({session:{completed:true,safety_paused:false,is_demo:true}});
    app.complete();assert.match(ctx.__element('#app').innerHTML,/演示流程完成/);
    app.adminLogin();assert.match(ctx.__element('#app').innerHTML,/管理员PIN/);
    ctx.fetch=async url=>url.includes('/session/')?response({
      participant_id:'P1',session_id:'s1',responses:[{section:'A',question_text:'Q',corrected_text:'A',asr_text:'A',audio_file:''}]
    }):response({sessions:[{session_id:'s1',participant_id:'P1',created_at:'now',completed:false,response_count:0}]});
    await app.loadAdmin('2468');assert.match(ctx.__element('#app').innerHTML,/访谈列表/);
    app.renderAdmin('2468',[]);assert.match(ctx.__element('#app').innerHTML,/暂无访谈记录/);
    await app.showSession('2468','s1');assert.match(ctx.__element('#sessionDetail').innerHTML,/P1/);
  });
});

describe('recording state machine',()=>{
  function session(){return {session_id:'s1',responses:[],completed:false,question:{id:'q1',text:'Q'}}}

  test('microphone, start, finish, pause and release',async()=>{
    app.setState({session:session(),stream:null,continuousPaused:false,aiSpeaking:false});
    await app.requestMicrophone();assert.equal(app.getState().stream.active,true);
    await app.startContinuousRecording();assert.equal(app.getState().mediaRecorder.state,'recording');
    app.setState({hasSpoken:false});app.finishContinuousTurn();
    assert.match(ctx.__element('#toast').textContent,/还没有检测到/);
    app.toggleContinuousPause();assert.equal(app.getState().continuousPaused,true);
    app.toggleContinuousPause();assert.equal(app.getState().continuousPaused,false);
    app.releaseMicrophone();assert.equal(app.getState().stream,null);
  });

  test('discard, semantic recorder, cue and monitor functions',async()=>{
    app.setState({session:session(),stream:ctx.__stream,continuousMode:true,mediaRecorder:new ctx.MediaRecorder(ctx.__stream,{mimeType:'audio/webm'})});
    app.getState().mediaRecorder.start();
    app.startSemanticRecorder();assert.equal(app.getState().semanticRecorder.state,'recording');
    app.requestSemanticCue();assert.equal(app.getState().lastSemanticAt,10000);
    app.playBackchannel('listening',{reason:'test'});assert.equal(app.getState().backchannels.length,1);
    app.startListeningMonitor();assert.equal(app.getState().monitorFrame,1);
    app.stopListeningMonitor();assert.equal(app.getState().monitorFrame,null);
    app.setState({continuousPaused:true});
    app.discardCurrentRecording();assert.equal(app.getState().mediaRecorder.state,'inactive');
    assert.equal(app.getState().discardRecording,false);
  });

  test('semantic window and configure turn',async()=>{
    app.setState({session:session(),stream:ctx.__stream,mediaRecorder:new ctx.MediaRecorder(ctx.__stream,{mimeType:'audio/webm'}),endingRecording:false,backchannels:[]});
    app.getState().mediaRecorder.start();
    ctx.fetch=async()=>response({cue:'continue',source:'qwen',reason:'ok'});
    await app.processSemanticWindow(new Blob(['audio'],{type:'audio/webm'}));
    assert.equal(app.getState().semanticBusy,false);
    app.configureContinuousTurn();assert.equal(ctx.__element('#startListeningFallback').hidden,false);
  });

  test('manual toggle and redo',async()=>{
    app.setState({session:session(),stream:ctx.__stream});
    await app.toggleRecording();assert.equal(app.getState().mediaRecorder.state,'recording');
    app.redo();assert.equal(ctx.__element('#recordPanel').hidden,false);
  });
});

describe('upload recovery and answer submission',()=>{
  function setSession(){app.setState({session:{session_id:'s1',responses:[],completed:false,question:{id:'q1'}},continuousMode:true,stream:ctx.__stream})}

  test('upload retries only retryable errors',async()=>{
    setSession();app.setSleep(async()=>{});
    let attempts=0;
    ctx.fetch=async()=>{attempts++;if(attempts<3)throw new TypeError('network');return response({asr_text:'回答',duration_seconds:1})};
    const result=await app.uploadAudioWithRetry({blob:new Blob(['a'],{type:'audio/webm'}),encoded:'',uploadId:'u1'});
    assert.equal(result.asr_text,'回答');assert.equal(attempts,3);
    ctx.fetch=async()=>response({error:'bad'},400);
    await assert.rejects(app.uploadAudioWithRetry({blob:new Blob(['a']),encoded:'',uploadId:'u2'}),error=>error.status===400);
  });

  test('recording creates pending upload and sends answer',async()=>{
    setSession();
    app.setState({mediaRecorder:{mimeType:'audio/webm'},chunks:[new Blob(['audio'])],backchannels:[]});
    let calls=0;
    ctx.fetch=async url=>{
      calls++;
      if(url.endsWith('/audio'))return response({asr_text:'识别回答',duration_seconds:1});
      if(url.endsWith('/answer'))return response({session_id:'s1',responses:[{}],completed:true});
      return response({});
    };
    await app.uploadRecording();
    assert.equal(calls,2);assert.equal(app.getState().pendingUpload,null);
  });

  test('failed upload keeps recording and exposes retry',async()=>{
    setSession();app.setSleep(async()=>{});
    app.setState({pendingUpload:{blob:new Blob(['a'],{type:'audio/webm'}),encoded:'',uploadId:'u',uploadResult:null,responseCount:0}});
    ctx.fetch=async()=>{throw new TypeError('down')};
    await app.sendPendingRecording();
    assert.ok(app.getState().pendingUpload);
    assert.equal(ctx.__element('#finishTurn').textContent,'重试上传');
  });

  test('demo and regular answer submission functions',async()=>{
    setSession();
    ctx.__element('#demoText').value='示例回答';
    ctx.fetch=async url=>url.includes('demo-live-cue')?response({cue:'none',text:'不插话',reason:'ok'}):response({session_id:'s1',responses:[{}],completed:true});
    await app.demoLiveCue();assert.equal(app.getState().demoCues.length,1);
    await app.submitDemoAnswer();assert.equal(app.getState().demoCues.length,0);
    app.setState({session:{session_id:'s1',responses:[]}});ctx.__element('#transcriptText').value='人工确认';
    await app.submitAnswer();
    app.setState({session:{question:{id:'unknown'}}});app.fillDemoAnswer();
    assert.match(ctx.__element('#demoText').value,/展示流程/);
  });
});
