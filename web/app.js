'use strict';

/* ============ utilities ============ */
const $=(s,r=document)=>r.querySelector(s);
const $$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const uid=(p='')=>p+Math.random().toString(36).slice(2,9)+Date.now().toString(36).slice(-4);
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
function hash(str){let h=5381;for(let i=0;i<str.length;i++)h=((h<<5)+h+str.charCodeAt(i))|0;return (h>>>0).toString(36)}
const normq=s=>String(s||'').toLowerCase().replace(/[“”"‘’'`]/g,"'").replace(/[—–]/g,'-').replace(/\s+/g,' ').trim();
const words=s=>(String(s||'').trim().match(/\S+/g)||[]).length;
function toast(msg,ms=4200){const t=document.createElement('div');t.className='toast';t.textContent=msg;$('#toasts').append(t);setTimeout(()=>t.remove(),ms)}
function fmtDate(ts){try{return new Date(ts).toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'})}catch{return ''}}

/* ============ fixed looks ============ */
const POST={paper:'#F1EEE6',ink:'#2A3346',soft:'#6B7385',stamp:'#2F5D9C',edge:'#DCD6C8'};
const PALETTE_COLOUR=['#C9B293','#8EA3B9','#A3B38B','#D49E78','#7C8CA3','#E6D8C2','#B97F78','#E2C15E'];
const PALETTE_MONO=['#2E2E2E','#5F5F5F','#8E8E8E','#BDBDBD','#DEDEDE'];
const STYLES={
  storybook:{name:'Storybook',emotion:'Childhood wonder',hint:'Gentle gouache and coloured pencil, rounded gentle lines',font:'"Patrick Hand", cursive',prompt:'Gentle children\'s storybook illustration in gouache and coloured pencil, soft rounded shapes, warm light'},
  vintage_postcard:{name:'Vintage postcard',emotion:'Nostalgia',hint:'Sepia engraving, fine cross-hatching, aged paper',font:'"Homemade Apple", Caveat, cursive',prompt:'Vintage postcard illustration in the style of an old engraving and etching, sepia ink, fine cross-hatching, faded print'},
  living_canvas:{name:'Living canvas',emotion:'Love and motherhood',hint:'Expressive Loving Vincent oil painting, rich impasto',font:'Kalam, cursive',prompt:'Expressive oil painting like Loving Vincent, heavy impasto, visible directional swirling brushstrokes'},
  illustrated_travelogue:{name:'Illustrated travelogue',emotion:'Travel and exploration',hint:'Ink field sketches, loose watercolour washes',font:'Caveat, cursive',prompt:'Travel sketchbook illustration: loose ink linework with watercolour washes, lively perspective'},
  literary_minimalism:{name:'Literary minimalism',emotion:'Personal growth',hint:'Single continuous fine line, generous empty space',font:'"Cormorant Garamond", serif',prompt:'Minimal fine-line illustration, a single continuous expressive line, generous empty space'},
  botanical_scrapbook:{name:'Botanical scrapbook',emotion:'Nature and discovery',hint:'Fine pencil studies, pressed paper and muted tones',font:'Caveat, cursive',prompt:'Botanical scrapbook page: watercolour botanical-plate illustration with fine linework, pressed flowers'},
  // legacy aliases
  pencil:{name:'Pencil sketch',emotion:'Monochrome',hint:'Soft graphite lines, light shading',font:'Kalam, cursive',prompt:'a soft black-and-white graphite pencil sketch'},
  ink:{name:'Ink drawing',emotion:'Monochrome',hint:'Fine lines, a few grey washes',font:'Spectral, serif',prompt:'a fine ink drawing: confident contour lines'},
  watercolor:{name:'Watercolour',emotion:'Storybook',hint:'Textured, translucent washes',font:'Kalam, cursive',prompt:'a textured watercolour study'},
  painterly:{name:'Restrained painterly',emotion:'Quiet',hint:'Layered strokes, quiet palette',font:'Spectral, serif',prompt:'a restrained painterly study'},
  oil:{name:'Oil painting',emotion:'Expressive',hint:'Thick, swirling brushstrokes, rich colour',font:'Kalam, cursive',prompt:'an expressive oil painting'}
};
const FULL_COLOUR=new Set(['oil', 'living_canvas', 'storybook', 'illustrated_travelogue', 'botanical_scrapbook']);
const TONES=[['','Let the letter decide'],['nostalgic','Nostalgic'],['joyful','Joyful'],['reflective','Reflective'],['adventurous','Adventurous'],['intimate','Intimate'],['philosophical','Philosophical'],['tender','Tender'],['hopeful','Hopeful'],['playful','Playful'],['bittersweet','Bittersweet']];
const LAYOUTS={overlay:{name:'Words over a faded sketch',hint:'The picture fills the postcard, softly faded behind your words'},window:{name:'Picture above, words below',hint:'A framed picture with the words on paper underneath'}};
const MODES={
  original:{name:'Original photo or video',hint:'Use it as it is (a video plays in the film with a soft painterly overlay)'},
  painted:{name:'AI-painted photograph',hint:'Your photo repainted, so no one is shown as they are'},
  illustration:{name:'AI-created illustration',hint:'Drawn from the story'},
  animated:{name:'Animated illustration',hint:'The picture, gently moving in the film'}
};
const AUDIENCES={donors:'Donors',beneficiaries:'Beneficiaries and their communities',partners:'Partners',public:'The public'};


/* ============ state ============ */
let P=null;                     // current story, in the server's JSON shape (+ photoMeta map for the views)
let ME=null;                    // signed-in user
const PERSONAL=()=>!!ME?.personal;
const S={impact:{ids:[],title:'',seconds:60,perStory:3,look:'postcards',layout:'overlay',music:true},health:null,view:'add',letterOpen:false,drawer:false,sel:null,busy:{},projects:[],saveState:'',car:0,modal:null,approveChecks:{},jobs:{},filmJob:null,seqNote:''};
const PIX=new Map();            // photoId -> canvas of the (blurred) photo as stored on the server
const ORIG=new Map();           // photoId -> canvas of the unblurred original, this tab only, never uploaded
const CACHE=new Map();

function newProject(){
  return {id:null,version:null,title:'',date:'',location:'',context:'',audience:'donors',sensitivity:'',letter:'',isExample:false,
    interp:null,interpConfirmed:false,answers:'',slides:[],photos:[],photoMeta:{},style:'storybook',pencil:false,interpretations:null,tone:'',people:'',layout:'overlay',showQuote:false,continuity:true,allowPhotoToClaude:false,
    film:{seconds:30,sound:false,soundKind:'room',showText:true,titleCard:true,look:'postcards',musicAssetId:null,musicName:'',musicVolume:.8},stamp:true,requireWriterReview:true,writerReviewWaiver:'',writerReview:null,status:'draft',approvedCurrent:false,blockers:[]};
}
function newSlide(o={}){return Object.assign({id:'s_'+uid(),text:'',source:'',visual:'',why:'',colour:false,photoId:null,mode:'illustration',svg:'',imageAssetId:null,imageCheck:null,checks:null,flags:[]},o)}
const isApproved=()=>!!(P&&P.approvedCurrent&&!S.dirty);

/* ============ API ============ */
class ApiError extends Error{constructor(status,msg,data){super(msg);this.status=status;this.data=data}}
async function api(method,path,body,{form=false}={}){
  const opt={method,credentials:'same-origin',headers:{}};
  if(body!==undefined){if(form)opt.body=body;else{opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(body)}}
  let r;
  try{r=await fetch(path,opt)}catch{throw new ApiError(0,'You appear to be offline. Check your connection and try again.')}
  let data=null;try{data=await r.json()}catch{}
  if(r.status===401&&!path.startsWith('/api/auth/')){ME=null;render();throw new ApiError(401,'Sign in to continue.')}
  if(!r.ok){const d=data?.detail;const msg=typeof d==='string'?d:d?.message||'That didn’t work. Try again.';throw new ApiError(r.status,msg,data)}
  return data;
}
function adopt(json,{keepView=true}={}){
  if(!json)return;
  const dirtyLocal=S.dirty;
  P=json;P.film=Object.assign({look:'postcards',musicAssetId:null,musicName:'',musicVolume:.8},P.film||{});P.photoMeta=Object.fromEntries((P.photos||[]).map(ph=>[ph.id,ph]));
  P.slides=(P.slides||[]).map(s=>newSlide(s));
  S.dirty=false;if(dirtyLocal)S.saveState='Saved';
  for(const ph of P.photos)if(ph.assetId&&!PIX.has(ph.id))loadPhoto(ph);
}
function body(){
  return {version:P.version,title:P.title,date:P.date,location:P.location,context:P.context,audience:P.audience,sensitivity:P.sensitivity,
    letter:P.letter,isExample:P.isExample,interp:P.interp,interpConfirmed:P.interpConfirmed,interpretations:P.interpretations,answers:P.answers,style:P.style,pencil:!!P.pencil,tone:P.tone||'',people:P.people||'',layout:P.layout||'overlay',showQuote:!!P.showQuote,
    continuity:P.continuity,allowPhotoToClaude:P.allowPhotoToClaude,film:P.film,stamp:P.stamp,requireWriterReview:P.requireWriterReview,writerReviewWaiver:P.writerReviewWaiver||'',
    slides:P.slides.map(s=>({id:s.id,text:s.text,source:s.source,visual:s.visual,why:s.why,colour:s.colour,photoId:s.photoId,mode:s.mode,svg:s.svg||'',checks:s.checks}))};
}

let saveTimer=null,saving=null;
function touch({render:r=false}={}){
  if(!P)return;
  S.dirty=true;S.editSeq=(S.editSeq||0)+1;S.saveState='Unsaved changes';paintSave();
  clearTimeout(saveTimer);saveTimer=setTimeout(saveNow,900);
  if(r)render();
}
function paintSave(){const el=$('#savestate');if(el)el.textContent=S.saveState}
function fieldFocused(){const t=document.activeElement?.tagName;return t==='TEXTAREA'||(t==='INPUT'&&document.activeElement.type==='text')}
function softRender(){if(fieldFocused())S.needsRender=true;else render()}
document.addEventListener('focusout',()=>setTimeout(()=>{if(S.needsRender&&!fieldFocused()){S.needsRender=false;render()}},0));
function adoptMeta(json){Object.assign(P,{id:json.id,version:json.version,status:json.status,approvedCurrent:json.approvedCurrent,blockers:json.blockers,sig:json.sig,approvedAt:json.approvedAt,writerReview:json.writerReview})}
async function saveNow(){
  clearTimeout(saveTimer);
  if(!P||!S.dirty)return;
  if(saving){await saving;if(!S.dirty)return}
  saving=(async()=>{
    S.saveState='Saving…';paintSave();
    const seq=S.editSeq||0,wasApproved=P.approvedCurrent;
    try{
      const json=P.id?await api('PUT','/api/projects/'+P.id,body()):await api('POST','/api/projects',body());
      if((S.editSeq||0)!==seq){adoptMeta(json);S.dirty=true;saveTimer=setTimeout(saveNow,900)}   // typing continued: keep local text
      else{adopt(json);S.saveState='Saved'}
      if(wasApproved&&!P.approvedCurrent)toast('Edited since approval. Approve again before exporting.');
      softRender();
    }catch(e){
      S.saveState='Not saved';
      if(e.status===409){S.modal={type:'confirm',title:'This story changed somewhere else',body:'A newer version was saved from another tab or by a colleague. Reload it to continue; unsaved edits in this tab will be lost.',ok:'Reload the story',run:async()=>{adopt(await api('GET','/api/projects/'+P.id))}};render()}
      else toast(e.message);
    }
    paintSave();
  })();
  await saving;saving=null;
}
async function ensureSaved(){ if(!P.id)S.dirty=true; if(S.dirty) await saveNow(); if(!P.id) throw new ApiError(0,'The story couldn’t be saved. Check your connection and try again.'); }

async function loadProjects(){try{S.projects=await api('GET','/api/projects')}catch{S.projects=[]}}

/* ============ sample stories (invented, clearly labelled) ============ */
const EXAMPLES=[
{key:'ex-paint',title:'Green footprints',date:'',location:'',context:'Written by a facilitator at a partner learning centre after an open painting session.',audience:'donors',
sensitivity:'Meera is a young child. If this is shared publicly, do not show her face or use her real name.',
letter:`Dear friends at Sama,

I wanted to write about Tuesday afternoon, because I haven't stopped thinking about it.

We had rolled out a long sheet of brown paper on the floor of the learning room and put out the paints and brushes. Most of the children went straight for the brushes. Meera, who is four, looked at the brushes for a long time and then left them where they were.

She put both hands in the yellow. Then the blue. She pressed her palms down near the edge of the paper and watched the colour spread into the creases of her fingers. After a while she sat down, took off her chappals, and stepped into the green.

I almost said something. I had my mouth open to say, "Use the brush, Meera." I am glad I didn't. She walked very slowly from one end of the paper to the other, looking back over her shoulder at the footprints, as if checking that they were still following her.

When she was finished she didn't say anything about it. She just stood at the end of the paper with green feet and looked at the whole thing. Then she went to wash.

I keep thinking about how many times a day we tell children how to do things. That afternoon she didn't need us to.

The paper is still drying on the wall.

With warmth,
Kavita`,
interp:{centre:'A facilitator watches a four-year-old leave the brushes aside and paint with her hands and feet, and chooses not to correct her.',
point_of_view:'Kavita, a facilitator, writing to the Sama team about an afternoon she witnessed.',tone:'Quiet, tender, reflective',
key_moment:'Kavita is about to say "Use the brush, Meera" and stops herself.',
change:'Kavita notices how often adults tell children how to do things; that afternoon, Meera didn\'t need it.',
carry_forward:'The quiet pleasure of letting a child find her own way.',
must_stay_accurate:['Meera is four','It happened on a Tuesday afternoon','Brown paper on the floor of the learning room','Yellow, then blue on her hands; green on her feet','She took off her chappals','The paper is still drying on the wall'],
keep_private:['Meera\'s real name if shared publicly','The name and location of the partner learning centre','Meera\'s face'],
continuity:'A small girl of four in everyday clothes, barefoot, chappals set aside; a long sheet of brown paper on a learning-room floor; yellow and blue handprints and green footprints; other children with brushes further away.',
questions:[],language:'English'},
slides:[
{text:'Tuesday afternoon. A long sheet of brown paper on the floor, and brushes for everyone.',source:'We had rolled out a long sheet of brown paper on the floor of the learning room and put out the paints and brushes.',visual:'A long strip of brown paper running across a learning-room floor, paint pots and brushes laid along its edge, afternoon light from a window.',why:'Sets the scene and the expectation the rest of the story quietly overturns.',colour:false},
{text:'Meera looked at the brushes for a long time. Then she left them where they were.',source:'looked at the brushes for a long time and then left them where they were.',visual:'A small girl crouched at the edge of the paper, studying a row of brushes, hands resting on her knees; seen from the side, face turned away.',why:'Introduces Meera through a choice she makes, not through a label.',colour:false},
{text:'Both hands in the yellow. Then the blue.',source:'She put both hands in the yellow. Then the blue.',visual:'Close view of two small palms pressed onto brown paper, yellow and blue spreading into the creases of the fingers.',why:'The first touch of colour, and the first colour in the sequence.',colour:true},
{text:'She took off her chappals and stepped into the green.',source:'took off her chappals, and stepped into the green.',visual:'A pair of chappals set aside on the floor; a small bare foot lifting from a tray of green paint.',why:'The moment grows from hands to the whole body.',colour:true},
{text:'I had my mouth open to say, “Use the brush.” I’m glad I didn’t.',source:'I had my mouth open to say, "Use the brush, Meera." I am glad I didn\'t.',visual:'From behind an adult\'s shoulder: the girl walking slowly along the paper, glancing back at a trail of green footprints.',why:'The emotional turn: the writer\'s choice to step back.',colour:true},
{text:'The paper is still drying on the wall.',source:'The paper is still drying on the wall.',visual:'The long painted sheet pinned to a wall, handprints and footprints in yellow, blue and green, an empty floor below.',why:'Ends on a grounded detail rather than a lesson.',colour:true}]},
{key:'ex-laptop',title:'The silver moon',date:'',location:'',context:'A student\'s letter to the unknown person who donated a refurbished laptop.',audience:'donors',
sensitivity:'Arjun is a minor. Leave out his surname, school and village.',
letter:`To whoever had this laptop before me,

I don't know your name. The lady from the centre said you gave it so someone else could use it, and that someone is me. I am Arjun, I am in Class 9.

There is a mark on the lid where a sticker used to be, and one sticker that is still there, a small silver moon. I didn't take it off. I hope you don't mind.

The battery lasts about two hours, so my sister and I made a timetable. She takes the first hour after dinner for her typing practice and I take the second. Sometimes we argue about the minutes.

I am learning to type in Marathi and English. My Marathi is faster. My English is getting better.

Last week I wrote my first small program. It only prints our names in a box made of stars, but it worked the third time, and my sister clapped.

I wonder sometimes what you used it for. Maybe you also wrote your first program on it.

Thank you for not throwing it away.

Arjun`,
interp:{centre:'A Class 9 student writes to the stranger who gave away his laptop, describing the small shared life it now has with him and his sister.',
point_of_view:'Arjun, writing directly to the unknown previous owner.',tone:'Warm, plain, a little playful',
key_moment:'His first small program, names in a box of stars, works on the third try and his sister claps.',
change:'The laptop has become part of the siblings\' evenings, shared by timetable.',
carry_forward:'A quiet connection between two strangers through one object that wasn\'t thrown away.',
must_stay_accurate:['Arjun is in Class 9','The silver moon sticker is still on the lid','The battery lasts about two hours','His sister takes the first hour after dinner, Arjun the second','He is learning to type in Marathi and English','The program prints their names in a box made of stars','It worked the third time'],
keep_private:['Arjun\'s surname, school or village','His sister\'s name (not given; keep it that way)','The centre\'s exact location'],
continuity:'A teenage boy and his younger or older sister (age not given) at a table in the evening; a used laptop with a small silver moon sticker and a faint mark where another sticker used to be; a handwritten timetable.',
questions:['The letter implies home ("after dinner") but doesn\'t say where they use the laptop. Keep the setting general?'],language:'English'},
slides:[
{text:'To whoever had this laptop before me: I don’t know your name.',source:'I don\'t know your name.',visual:'A used laptop, closed, on a plain table; on the lid a faint rectangle where a sticker used to be, and a small moon sticker.',why:'Opens with who is speaking and to whom, a stranger.',colour:false},
{text:'One sticker is still there, a small silver moon. I didn’t take it off.',source:'a small silver moon. I didn\'t take it off.',visual:'A fingertip resting beside a small moon sticker on a scuffed laptop lid.',why:'The detail that ties two strangers together.',colour:false},
{text:'The battery lasts about two hours, so my sister and I made a timetable.',source:'The battery lasts about two hours, so my sister and I made a timetable.',visual:'Two siblings at a table after dinner, a handwritten timetable beside the laptop, plates cleared to one side; seen from behind.',why:'Shows the laptop as something shared and planned around.',colour:false},
{text:'Sometimes we argue about the minutes.',source:'Sometimes we argue about the minutes.',visual:'The sister tapping the timetable while the boy keeps typing, both seen from the side.',why:'A real, ordinary moment that keeps the story honest.',colour:false},
{text:'My first small program worked the third time, and my sister clapped.',source:'it worked the third time, and my sister clapped.',visual:'A laptop screen glowing with a box of star shapes around two short rows of abstract marks; the sister\'s hands mid-clap at the edge of the frame.',why:'The key moment, and the first colour in the sequence.',colour:true},
{text:'Thank you for not throwing it away.',source:'Thank you for not throwing it away.',visual:'The laptop open on the table in lamplight, the small moon sticker catching the light, the timetable beside it.',why:'Closes by speaking back to the stranger.',colour:true}]}
];
async function openExample(ex){
  const p=newProject();
  Object.assign(p,{title:ex.title,date:ex.date,location:ex.location,context:ex.context,audience:ex.audience,sensitivity:ex.sensitivity,letter:ex.letter,isExample:true,
    interp:JSON.parse(JSON.stringify(ex.interp)),interpConfirmed:true,slides:ex.slides.map(s=>newSlide(s))});
  P=p;PIX.clear();ORIG.clear();CACHE.clear();S.dirty=true;
  try{await saveNow();S.view='shape';S.drawer=false;render()}catch(e){toast(e.message)}
}

/* ============ jobs (pictures and film are made on the GPU, in the background) ============ */
let pollTimer=null;
function activeJobs(){return Object.values(S.jobs).filter(j=>['queued','running','checking'].includes(j.status))}
async function pollJobs(){
  clearTimeout(pollTimer);
  if(!P?.id)return;
  try{
    const list=await api('GET',`/api/projects/${P.id}/jobs`);
    S.jobs={};
    for(const j of list.reverse())S.jobs[j.kind==='film'?'film':j.slideId]=j;
    await refreshIfNewPictures();
    softRender();
  }catch{}
  if(activeJobs().length)pollTimer=setTimeout(pollJobs,2500);
}
async function refreshIfNewPictures(){
  // a finished picture job whose result the story doesn't show yet: fetch the story (unless the user is mid-edit)
  const stale=Object.values(S.jobs).some(j=>j.kind==='picture'&&j.status==='done'&&j.resultAssetId&&P.slides.some(s=>s.id===j.slideId&&s.imageAssetId!==j.resultAssetId&&!S.seenAssets?.has(j.resultAssetId)));
  if(!stale)return;
  if(S.dirty){await saveNow();}
  if(!S.dirty){adopt(await api('GET','/api/projects/'+P.id));
    S.seenAssets=new Set(Object.values(S.jobs).map(j=>j.resultAssetId).filter(Boolean))}
}
async function makePicture(id){
  try{await ensureSaved();const j=await api('POST',`/api/projects/${P.id}/slides/${id}/picture`);S.jobs[id]=j;await refreshIfNewPictures();render();pollJobs()}
  catch(e){toast(e.message)}
}
async function makeFilm(){
  try{await ensureSaved();const j=await api('POST',`/api/projects/${P.id}/film`);S.jobs.film=j;render();pollJobs()}
  catch(e){toast(e.message)}
}
async function cancelJob(j){try{await api('POST',`/api/jobs/${j.id}/cancel`);pollJobs()}catch(e){toast(e.message)}}

/* ============ AI calls (prompts live on the server) ============ */
async function aiCall(path,busyKey,body={}){
  S.busy[busyKey]=true;render();
  try{await ensureSaved();const r=await api('POST',`/api/projects/${P.id}${path}`,body);adopt(r);return r}
  catch(e){toast(e.message);return null}
  finally{delete S.busy[busyKey];render()}
}

/* ============ photos: cleaned on arrival, session only ============ */
async function fileToCanvas(file){
  let src;
  try{src=await createImageBitmap(file,{imageOrientation:'from-image'})}
  catch{src=await new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>{const i=new Image();i.onload=()=>res(i);i.onerror=rej;i.src=r.result};r.onerror=rej;r.readAsDataURL(file)})}
  const w=src.width,h=src.height,s=Math.min(1,1600/Math.max(w,h));
  const c=document.createElement('canvas');c.width=Math.round(w*s);c.height=Math.round(h*s);
  c.getContext('2d').drawImage(src,0,0,c.width,c.height);   // re-drawn pixels only: no EXIF, GPS or camera data survive
  if(src.close)src.close();
  return c;
}
async function addPhotos(files){
  const ok=[...files].filter(f=>/^image\/(jpeg|png|webp)$/.test(f.type));
  if(ok.length<files.length)toast('Use JPEG, PNG or WebP photos.');
  const pending=[];
  for(const f of ok){try{pending.push({tmp:uid('t'),file:f,canvas:await fileToCanvas(f),caption:'',permission:false,permissionFrom:'',permissionScope:'',vulnerable:false,guardianConsent:false,identifiableOk:false,blurs:[]})}catch{toast(`${f.name} couldn’t be opened.`)}}
  if(!pending.length)return;
  S.pendingPhotos=pending;S.modal={type:'photo',pending:true,i:0};render();
}
async function uploadPending(ph){
  if(!P.id){await ensureSaved()}
  const blurred=blurCanvas(ph.canvas,ph.blurs);
  const fd=new FormData();
  fd.append('file',await canvasBlob(blurred,'image/jpeg',.92),ph.file.name.replace(/\.\w+$/,'')+'.jpg');
  fd.append('meta',JSON.stringify(consentOf(ph)));
  const json=await api('POST',`/api/projects/${P.id}/photos`,fd,{form:true});
  const before=new Set(Object.keys(P.photoMeta));
  adopt(json);
  const newId=Object.keys(P.photoMeta).find(id=>!before.has(id));
  if(newId){PIX.set(newId,blurred);ORIG.set(newId,ph.canvas)}
}
const consentOf=m=>({caption:m.caption||'',permission:!!m.permission,permissionFrom:m.permissionFrom||'',permissionScope:m.permissionScope||'',vulnerable:!!m.vulnerable,guardianConsent:!!m.guardianConsent,identifiableOk:!!m.identifiableOk,blurs:m.blurs||[]});
async function loadPhoto(ph){
  const img=await serverImage(ph.assetId);if(!img)return;
  const c=document.createElement('canvas');c.width=img.naturalWidth;c.height=img.naturalHeight;c.getContext('2d').drawImage(img,0,0);
  PIX.set(ph.id,c);softRender();
}
function serverImage(assetId){
  const key='asset:'+assetId;if(CACHE.has(key))return CACHE.get(key);
  const pr=new Promise(res=>{const i=new Image();i.onload=()=>res(i);i.onerror=()=>res(null);i.src='/api/assets/'+assetId});
  CACHE.set(key,pr);return pr;
}
function blurCanvas(base,rects){
  const c=document.createElement('canvas');c.width=base.width;c.height=base.height;const x=c.getContext('2d');x.drawImage(base,0,0);
  for(const b of (rects||[])){
    const rx=b.x*c.width,ry=b.y*c.height,rw=Math.max(4,b.w*c.width),rh=Math.max(4,b.h*c.height);
    const t=document.createElement('canvas');const f=Math.max(6,Math.round(Math.min(rw,rh)/10));
    t.width=Math.max(1,Math.round(rw/f));t.height=Math.max(1,Math.round(rh/f));
    t.getContext('2d').drawImage(c,rx,ry,rw,rh,0,0,t.width,t.height);
    x.save();x.imageSmoothingEnabled=true;x.filter='blur(6px)';x.drawImage(t,0,0,t.width,t.height,rx,ry,rw,rh);x.restore();
    x.drawImage(t,0,0,t.width,t.height,rx,ry,rw,rh);
  }
  return c;
}
function clearPhotoCache(id){for(const k of [...CACHE.keys()])if(k.includes(id))CACHE.delete(k)}
function photoUsable(id){const m=P.photoMeta[id];return !!(m&&m.permission&&PIX.has(id))}
function photoSource(id){return PIX.get(id)||null}
const canvasBlob=(c,type='image/png',q)=>new Promise(r=>c.toBlob(r,type,q));

/* ============ painted photograph (computed on this device) ============ */
function boxBlur(src,w,h,r){
  const tmp=new Float32Array(w*h),out=new Float32Array(w*h);
  for(let y=0;y<h;y++){let acc=0;const o=y*w;for(let x=-r;x<=r;x++)acc+=src[o+clamp(x,0,w-1)];
    for(let x=0;x<w;x++){tmp[o+x]=acc/(2*r+1);acc+=src[o+clamp(x+r+1,0,w-1)]-src[o+clamp(x-r,0,w-1)]}}
  for(let x=0;x<w;x++){let acc=0;for(let y=-r;y<=r;y++)acc+=tmp[clamp(y,0,h-1)*w+x];
    for(let y=0;y<h;y++){out[y*w+x]=acc/(2*r+1);acc+=tmp[clamp(y+r+1,0,h-1)*w+x]-tmp[clamp(y-r,0,h-1)*w+x]}}
  return out;
}
function rng(seed){let s=seed>>>0||1;return()=>(s=(s*1664525+1013904223)>>>0)/4294967296}
function painted(id,style,colour){
  const src=photoSource(id);if(!src)return null;
  const key='paint:'+id+':'+style+':'+colour+':'+(P.photoMeta[id]?.assetId||'');
  const origStyle=style;
  if(CACHE.has(key))return CACHE.get(key);
  const s=Math.min(1,1000/Math.max(src.width,src.height));const w=Math.round(src.width*s),h=Math.round(src.height*s);
  const c=document.createElement('canvas');c.width=w;c.height=h;const x=c.getContext('2d');x.drawImage(src,0,0,w,h);
  const img=x.getImageData(0,0,w,h),d=img.data,N=w*h;
  const R=new Float32Array(N),G=new Float32Array(N),B=new Float32Array(N),L=new Float32Array(N);
  for(let i=0;i<N;i++){R[i]=d[i*4];G[i]=d[i*4+1];B[i]=d[i*4+2];L[i]=.299*R[i]+.587*G[i]+.114*B[i]}
  const sob=new Float32Array(N);
  for(let y=1;y<h-1;y++)for(let xx=1;xx<w-1;xx++){const i=y*w+xx;
    const gx=-L[i-w-1]-2*L[i-1]-L[i+w-1]+L[i-w+1]+2*L[i+1]+L[i+w+1];
    const gy=-L[i-w-1]-2*L[i-w]-L[i-w+1]+L[i+w-1]+2*L[i+w]+L[i+w+1];sob[i]=Math.hypot(gx,gy)}
  const rand=rng(hash(id+origStyle)|0);const paper=[241,238,230];
  const sat=FULL_COLOUR.has(style)?1:colour?0.62:0;if(style==='oil')style='painterly';
  if(style==='pencil'){
    const inv=new Float32Array(N);for(let i=0;i<N;i++)inv[i]=255-L[i];
    const bi=boxBlur(boxBlur(inv,w,h,6),w,h,6);
    for(let i=0;i<N;i++){let v=Math.min(255,L[i]*255/Math.max(1,255-bi[i]));v=255-(255-v)*1.35;v=clamp(v+(rand()-.5)*14,0,255);
      const k=v/255;d[i*4]=paper[0]*k+30*(1-k);d[i*4+1]=paper[1]*k+30*(1-k);d[i*4+2]=paper[2]*k+34*(1-k)}
  }else if(style==='ink'){
    const bl=boxBlur(L,w,h,2);
    for(let i=0;i<N;i++){const lvl=Math.round(bl[i]/255*3)/3;let v=255-(255-lvl*255)*.42;
      if(sob[i]>150)v=Math.min(v,40+ (255-sob[i])*.1);v=clamp(v+(rand()-.5)*8,0,255);const k=v/255;
      d[i*4]=paper[0]*k+24*(1-k);d[i*4+1]=paper[1]*k+26*(1-k);d[i*4+2]=paper[2]*k+32*(1-k)}
  }else if(style==='watercolor'){
    const r=boxBlur(R,w,h,3),g=boxBlur(G,w,h,3),b=boxBlur(B,w,h,3);
    for(let i=0;i<N;i++){let rr=Math.round(r[i]/255*6)/6*255,gg=Math.round(g[i]/255*6)/6*255,bb=Math.round(b[i]/255*6)/6*255;
      const l=.299*rr+.587*gg+.114*bb;rr=l+(rr-l)*sat;gg=l+(gg-l)*sat;bb=l+(bb-l)*sat;
      rr=rr*.72+paper[0]*.28;gg=gg*.72+paper[1]*.28;bb=bb*.72+paper[2]*.28;
      const e=Math.min(1,sob[i]/380)*70;const n=(rand()-.5)*16;
      d[i*4]=clamp(rr-e+n,0,255);d[i*4+1]=clamp(gg-e+n,0,255);d[i*4+2]=clamp(bb-e+n,0,255)}
  }
  if(style!=='painterly'){x.putImageData(img,0,0)}
  else{
    const r=boxBlur(R,w,h,2),g=boxBlur(G,w,h,2),b=boxBlur(B,w,h,2);
    x.fillStyle=`rgb(${paper})`;x.fillRect(0,0,w,h);x.lineCap='round';
    const strokes=Math.round(N/55);
    for(let k=0;k<strokes;k++){const px=Math.floor(rand()*w),py=Math.floor(rand()*h),i=py*w+px;
      let rr=r[i],gg=g[i],bb=b[i];const l=.299*rr+.587*gg+.114*bb;rr=l+(rr-l)*sat;gg=l+(gg-l)*sat;bb=l+(bb-l)*sat;
      const xi=clamp(px,1,w-2),yi=clamp(py,1,h-2),j=yi*w+xi;const ang=Math.atan2(L[j+w]-L[j-w],L[j+1]-L[j-1])+Math.PI/2;
      const len=sob[i]>120?5:11+rand()*9;x.lineWidth=sob[i]>120?2.4:5+rand()*4;
      x.strokeStyle=`rgba(${rr|0},${gg|0},${bb|0},.72)`;x.beginPath();
      x.moveTo(px-Math.cos(ang)*len,py-Math.sin(ang)*len);x.lineTo(px+Math.cos(ang)*len,py+Math.sin(ang)*len);x.stroke()}
  }
  CACHE.set(key,c);return c;
}

/* ============ illustrations: Claude draws SVG, the page adds the medium ============ */
const OK_TAGS=new Set(['g','path','circle','ellipse','rect','line','polyline','polygon']);
const OK_ATTR=new Set(['d','cx','cy','r','rx','ry','x','y','width','height','x1','y1','x2','y2','points','fill','stroke','stroke-width','opacity','fill-opacity','stroke-opacity','transform','class','stroke-dasharray','stroke-linecap','stroke-linejoin','fill-rule']);
function sanitizeSvg(raw){
  const m=String(raw||'').match(/<svg[\s\S]*<\/svg>/i);if(!m)return null;
  const doc=new DOMParser().parseFromString(m[0],'image/svg+xml');
  const root=doc.documentElement;if(!root||root.nodeName.toLowerCase()!=='svg'||doc.querySelector('parsererror'))return null;
  const vb=(root.getAttribute('viewBox')||'0 0 1200 1000').split(/[\s,]+/).map(Number);
  const out=[];let count=0;
  const walk=(el,depth)=>{
    const tag=el.nodeName.toLowerCase();if(!OK_TAGS.has(tag)||depth>12)return '';
    count++;if(count>1500)return '';
    let attrs='';
    for(const a of el.attributes){const n=a.name.toLowerCase();if(!OK_ATTR.has(n))continue;const v=a.value;
      if(/url\(|javascript:|expression|[<>]/i.test(v))continue;
      if(n==='class'){const cl=v.split(/\s+/).filter(c=>c==='line'||c==='wash').join(' ');if(cl)attrs+=` class="${cl}"`;continue}
      attrs+=` ${n}="${esc(v)}"`}
    const kids=[...el.children].map(k=>walk(k,depth+1)).join('');
    return `<${tag}${attrs}>${kids}</${tag}>`;
  };
  for(const k of root.children)out.push(walk(k,0));
  const body=out.join('');if(body.length<80)return null;
  const [vx,vy,vw,vh]=vb.length===4&&vb.every(n=>isFinite(n))&&vb[2]>0&&vb[3]>0?vb:[0,0,1200,1000];
  const sc=Math.max(1200/vw,1000/vh);
  const tr=(vx||vy||vw!==1200||vh!==1000)?`translate(${(1200-vw*sc)/2} ${(1000-vh*sc)/2}) scale(${sc}) translate(${-vx} ${-vy})`:'';
  return tr?`<g transform="${tr}">${body}</g>`:body;
}
function buildSvg(body,style,colour){
  const disp=style==='ink'?2:style==='pencil'?3.5:4;
  const lineCol=style==='pencil'?'#4A4A4A':'#262626';
  const washOp=style==='watercolor'?.58:style==='painterly'?.72:.42;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1000" viewBox="0 0 1200 1000">
<defs>
<filter id="rough" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="2" seed="3"/><feDisplacementMap in="SourceGraphic" scale="${disp}"/></filter>
<filter id="bleed" x="-10%" y="-10%" width="120%" height="120%"><feTurbulence type="fractalNoise" baseFrequency="0.018" numOctaves="3" seed="7" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="${style==='painterly'?26:18}" result="d"/><feGaussianBlur in="d" stdDeviation="${style==='painterly'?1.2:2.4}"/></filter>
<filter id="mono"><feColorMatrix type="saturate" values="0"/></filter>
<filter id="grain"><feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="11"/><feColorMatrix type="matrix" values="0 0 0 0 0.45  0 0 0 0 0.42  0 0 0 0 0.37  0 0 0 0.11 0"/></filter>
<style>.line{fill:none;stroke-linecap:round;stroke-linejoin:round;filter:url(#rough)}.line:not([stroke]){stroke:${lineCol}}.wash{filter:url(#bleed);opacity:${washOp};stroke:none}</style>
</defs>
<rect width="1200" height="1000" fill="${POST.paper}"/>
<g${colour?'':' filter="url(#mono)"'}>${body}</g>
<rect width="1200" height="1000" filter="url(#grain)"/>
</svg>`;
}
function svgImage(svg){
  const key='svg:'+hash(svg);
  if(CACHE.has(key))return CACHE.get(key);
  const pr=new Promise(res=>{const i=new Image();i.onload=()=>res(i);i.onerror=()=>res(null);i.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg)});
  CACHE.set(key,pr);return pr;
}
function slideSvg(sl){return sl.svg?buildSvg(sl.svg,P.style==='oil'?'painterly':P.style,sl.colour||FULL_COLOUR.has(P.style)):''}

/* ============ postcard rendering (preview and export share one renderer) ============ */
let grainTile=null;
function grain(){
  if(grainTile)return grainTile;
  const c=document.createElement('canvas');c.width=c.height=256;const x=c.getContext('2d');const d=x.createImageData(256,256);const r=rng(42);
  for(let i=0;i<d.data.length;i+=4){const v=200+r()*55;d.data[i]=v;d.data[i+1]=v*.98;d.data[i+2]=v*.93;d.data[i+3]=26}
  x.putImageData(d,0,0);x.strokeStyle='rgba(120,105,80,.06)';
  for(let k=0;k<60;k++){x.beginPath();const sx=r()*256,sy=r()*256;x.moveTo(sx,sy);x.quadraticCurveTo(sx+r()*20,sy+r()*20,sx+r()*40-20,sy+r()*40-20);x.stroke()}
  grainTile=c;return c;
}
function washFallback(ctx,x,y,w,h,seed,colour){
  const r=rng(seed);ctx.save();ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip();
  ctx.fillStyle='#E9E4D8';ctx.fillRect(x,y,w,h);
  const pal=colour?PALETTE_COLOUR:['#CFCAC0','#BDB8AE','#DAD5CB'];
  for(let k=0;k<9;k++){ctx.globalAlpha=.18+r()*.18;ctx.fillStyle=pal[Math.floor(r()*pal.length)];ctx.beginPath();
    const cx=x+r()*w,cy=y+r()*h,rad=Math.min(w,h)*(.15+r()*.3);
    for(let a=0;a<=Math.PI*2+.01;a+=Math.PI/9){const rr=rad*(.75+r()*.5);ctx.lineTo(cx+Math.cos(a)*rr,cy+Math.sin(a)*rr)}ctx.fill()}
  ctx.restore();
}
function drawCover(ctx,img,x,y,w,h,zoom=1,px=0,py=0){
  const iw=img.width||img.naturalWidth,ih=img.height||img.naturalHeight;if(!iw||!ih)return;
  const s=Math.max(w/iw,h/ih)*zoom,dw=iw*s,dh=ih*s;
  ctx.drawImage(img,x+(w-dw)/2+px*(dw-w)/2,y+(h-dh)/2+py*(dh-h)/2,dw,dh);
}
function wrapLines(ctx,text,maxW){
  const out=[];
  for(const para of String(text||'').split('\n')){
    const ws=para.split(/\s+/).filter(Boolean);let line='';
    for(const w of ws){const t=line?line+' '+w:w;if(ctx.measureText(t).width>maxW&&line){out.push(line);line=w}else line=t}
    if(line)out.push(line);
  }
  return out;
}
function handFont(st){
  return (STYLES[st||P?.style]?.font) || 'Kalam, "Tiro Devanagari Hindi", cursive';
}
function fitText(ctx,text,maxW,sizes,st=null){
  const h = handFont(st);
  for(const s of sizes){ctx.font=`400 ${s}px ${h}`;const l=wrapLines(ctx,text,maxW);if(l.length<=2)return {size:s,lines:l,over:false}}
  const s=sizes[sizes.length-1];ctx.font=`400 ${s}px ${h}`;return {size:s,lines:wrapLines(ctx,text,maxW),over:true};
}
function measureLines(text,st=null){const c=document.createElement('canvas').getContext('2d');return fitText(c,text,936,[54,48,42,38],st)}

async function slideVisual(sl){
  if(sl.mode==='original'){if(!(sl.photoId&&photoUsable(sl.photoId)))return null;
    return P.photoMeta[sl.photoId]?.videoAssetId?gradedStill(sl.photoId,sl.colour):photoSource(sl.photoId)}
  if(sl.imageAssetId)return await serverImage(sl.imageAssetId);                 // the GPU picture
  if(sl.mode==='painted'&&sl.photoId&&photoUsable(sl.photoId))return painted(sl.photoId,P.style,sl.colour);   // instant preview until it's made
  if(sl.svg)return await svgImage(slideSvg(sl));
  return null;
}
function gradedStill(id,colour){
  // a frame of the user's video with the same artistic overlay the film gives the clip (film.video_grade)
  const src=photoSource(id);if(!src)return null;
  const mono=['pencil','ink'].includes(P.style)&&!colour;const key='grade:'+id+':'+P.style+':'+mono;
  if(CACHE.has(key))return CACHE.get(key);
  const c=document.createElement('canvas');c.width=src.width;c.height=src.height;const x=c.getContext('2d');
  x.filter=mono?'grayscale(1) contrast(1.06) brightness(1.03)':P.style==='oil'?'saturate(1.15) contrast(1.04)':'saturate(.6) contrast(1.03)';
  x.drawImage(src,0,0);x.filter='none';
  x.globalCompositeOperation='soft-light';x.fillStyle='rgba(222,200,160,.35)';x.fillRect(0,0,c.width,c.height);
  x.globalCompositeOperation='source-over';x.fillStyle=x.createPattern(grain(),'repeat');x.fillRect(0,0,c.width,c.height);
  const g=x.createRadialGradient(c.width/2,c.height/2,Math.min(c.width,c.height)*.35,c.width/2,c.height/2,Math.max(c.width,c.height)*.75);
  g.addColorStop(0,'rgba(0,0,0,0)');g.addColorStop(1,'rgba(0,0,0,.28)');x.fillStyle=g;x.fillRect(0,0,c.width,c.height);
  CACHE.set(key,c);return c;
}
async function renderPostcard(sl,i,n,W=1080){
  await fontsReady();
  const s=W/1080,H=Math.round(1350*s);
  const c=document.createElement('canvas');c.width=W;c.height=H;const x=c.getContext('2d');
  x.fillStyle=POST.paper;x.fillRect(0,0,W,H);
  x.save();x.scale(s,s);x.fillStyle=x.createPattern(grain(),'repeat');x.fillRect(0,0,1080,1350);x.restore();
  const bx=72*s,by=72*s,bw=936*s,bh=780*s;
  const img=await slideVisual(sl);
  let ft;
  if((P.layout||'overlay')==='overlay'){
    // the sketch fills the card, softly faded, with the words written over it like a postcard from another time
    const m=36*s;
    x.save();x.beginPath();x.rect(m,m,W-2*m,H-2*m);x.clip();
    if(img)drawCover(x,img,m,m,W-2*m,H-2*m);else washFallback(x,m,m,W-2*m,H-2*m,hash(sl.id)|0,sl.colour);
    x.fillStyle='rgba(241,238,230,.30)';x.fillRect(m,m,W-2*m,H-2*m);
    const g=x.createLinearGradient(0,H*.48,0,H-m);g.addColorStop(0,'rgba(241,238,230,0)');g.addColorStop(.45,'rgba(241,238,230,.78)');g.addColorStop(1,'rgba(241,238,230,.92)');
    x.fillStyle=g;x.fillRect(m,H*.48,W-2*m,H*.52);
    x.restore();
    x.save();x.globalAlpha=.55;x.fillStyle=x.createPattern(grain(),'repeat');x.fillRect(0,0,W,H);x.restore();
    x.strokeStyle=POST.edge;x.lineWidth=2*s;x.strokeRect(m,m,W-2*m,H-2*m);
    ft=fitText(x,sl.text||'',880*s,[58*s,52*s,46*s,40*s].map(Math.round));
    x.font=`400 ${ft.size}px ${handFont(P?.style)}`;x.textBaseline='alphabetic';x.textAlign='center';
    const lh=ft.size*1.32;let ty=H-300*s-(Math.min(3,ft.lines.length)-1)*lh/2;
    x.lineJoin='round';x.strokeStyle='rgba(241,238,230,.85)';x.lineWidth=7*s;
    for(const l of ft.lines.slice(0,3)){x.strokeText(l,W/2,ty);x.fillStyle=POST.ink;x.fillText(l,W/2,ty);ty+=lh}
    if(P.showQuote&&sl.source)drawQuote(x,sl.source,W/2,ty+6*s,800*s,s,'center');
    x.textAlign='left';
  }else{
    x.save();x.beginPath();x.rect(bx,by,bw,bh);x.clip();
    if(img)drawCover(x,img,bx,by,bw,bh);else washFallback(x,bx,by,bw,bh,hash(sl.id)|0,sl.colour);
    x.restore();
    x.strokeStyle=POST.edge;x.lineWidth=2*s;x.strokeRect(bx,by,bw,bh);
    ft=fitText(x,sl.text||'',936*s,[54*s,48*s,42*s,38*s].map(Math.round));
    x.fillStyle=POST.ink;x.font=`400 ${ft.size}px ${handFont(P?.style)}`;x.textBaseline='alphabetic';
    const lh=ft.size*1.32;let ty=by+bh+70*s+ft.size*.2;
    for(const l of ft.lines.slice(0,3)){x.fillText(l,bx,ty);ty+=lh}
    if(P.showQuote&&sl.source)drawQuote(x,sl.source,bx,ty+2*s,760*s,s,'left');
  }
  // postmark + sequence
  if(P.stamp){
    x.save();x.translate(W-150*s,H-118*s);x.rotate(-.18);x.globalAlpha=.55;x.strokeStyle=POST.stamp;x.fillStyle=POST.stamp;x.lineWidth=2.2*s;
    x.beginPath();x.arc(0,0,58*s,0,Math.PI*2);x.stroke();x.beginPath();x.arc(0,0,48*s,0,Math.PI*2);x.stroke();
    x.font=`500 ${15*s}px Spectral, Georgia, serif`;x.textAlign='center';
    const top=(P.location||'Sama').slice(0,16),bot=(P.date||'').slice(0,16);
    x.fillText(top,0,bot?-2*s:5*s);if(bot)x.fillText(bot,0,18*s);
    for(let k=0;k<4;k++){x.beginPath();x.moveTo(62*s+k*0,(-18+k*12)*s);x.bezierCurveTo(90*s,(-26+k*12)*s,110*s,(-10+k*12)*s,140*s,(-18+k*12)*s);x.stroke()}
    x.restore();
  }
  x.fillStyle=POST.soft;x.font=`400 ${20*s}px Spectral, Georgia, serif`;x.textAlign='left';x.fillText(`${i+1} / ${n}`,bx,H-58*s);
  return {canvas:c,over:ft.over};
}
function drawQuote(x,text,cx,y,maxW,s,align){
  // the writer's own words, small and quiet under the postcard line
  x.save();x.font=`italic 400 ${Math.round(25*s)}px Spectral, Georgia, serif`;x.fillStyle=POST.soft;x.textAlign=align;
  let ls=wrapLines(x,'“'+String(text).trim()+'”',maxW);if(ls.length>2){ls=ls.slice(0,2);ls[1]=ls[1].replace(/\s+\S*$/,'')+'…”'}
  for(const l of ls){x.fillText(l,cx,y+25*s);y+=34*s}x.restore();
}
let fontsP=null;
function fontsReady(){
  if(!fontsP)fontsP=Promise.all([
    document.fonts.load('400 40px Kalam'),
    document.fonts.load('400 40px "Patrick Hand"'),
    document.fonts.load('400 40px "Homemade Apple"'),
    document.fonts.load('400 40px Caveat'),
    document.fonts.load('400 40px "Cormorant Garamond"'),
    document.fonts.load('500 16px Spectral'),
    document.fonts.load('400 40px "Tiro Devanagari Hindi"')
  ]).catch(()=>{});
  return fontsP;
}

async function paintThumb(canvas,sl,i,n){
  const r=await renderPostcard(sl,i,n,540);
  canvas.width=540;canvas.height=675;canvas.getContext('2d').drawImage(r.canvas,0,0);
}

/* ============ film ============ */
function buildScenes(){
  return Promise.all(P.slides.map(async sl=>({img:await slideVisual(sl),text:sl.text,animated:sl.mode==='animated',colour:sl.colour,seed:hash(sl.id)|0})));
}
function filmTiming(n){
  const T=clamp(P.film.seconds,15,60);const title=P.film.titleCard&&P.title?3:0;
  return {T,title,dur:(T-title)/Math.max(1,n),fade:1.1};
}
function drawFilm(ctx,t,scenes,tm){
  const W=1080,H=1920;ctx.save();ctx.fillStyle=POST.paper;ctx.fillRect(0,0,W,H);ctx.restore();
  if(t<tm.title){drawTitle(ctx,t/tm.title,1);if(t>tm.title-tm.fade&&scenes[0])drawScene(ctx,scenes[0],(t-tm.title)/tm.dur,(t-(tm.title-tm.fade))/tm.fade,0,tm)}
  else{
    const lt=t-tm.title;const i=Math.min(scenes.length-1,Math.floor(lt/tm.dur));const loc=lt-i*tm.dur;
    drawScene(ctx,scenes[i],loc/tm.dur,1,i,tm);
    if(i+1<scenes.length&&loc>tm.dur-tm.fade)drawScene(ctx,scenes[i+1],(loc-tm.dur)/tm.dur,(loc-(tm.dur-tm.fade))/tm.fade,i+1,tm);
    if(t>tm.T-1){ctx.save();ctx.globalAlpha=clamp(t-(tm.T-1),0,1);ctx.fillStyle=POST.paper;ctx.fillRect(0,0,W,H);ctx.restore()}
  }
  ctx.save();ctx.fillStyle=ctx.createPattern(grain(),'repeat');ctx.fillRect(0,0,W,H);ctx.restore();
}
function drawTitle(ctx,p,a){
  ctx.save();ctx.globalAlpha=clamp(p*3,0,1)*a;ctx.fillStyle=POST.ink;ctx.textAlign='center';
  ctx.font=`400 76px ${HAND}`;const ls=wrapLines(ctx,P.title,860);let y=880-ls.length*48;for(const l of ls){ctx.fillText(l,540,y);y+=96}
  ctx.font='400 30px Spectral, Georgia, serif';ctx.fillStyle=POST.soft;const meta=[P.location,P.date].filter(Boolean).join(', ');if(meta)ctx.fillText(meta,540,y+30);
  ctx.restore();
}
function drawScene(ctx,sc,p,alpha,idx,tm){
  const ov=(P.layout||'overlay')==='overlay';
  const W=1080,IH=ov?1920:1340;alpha=clamp(alpha,0,1);if(alpha<=0)return;
  ctx.save();ctx.globalAlpha=alpha;ctx.fillStyle=POST.paper;ctx.fillRect(0,0,W,1920);
  const pp=clamp(p,-.3,1.3),dir=idx%2?1:-1;
  const zoom=1.04+.07*(pp+.3)/1.6+(sc.animated?.012*Math.sin(pp*Math.PI*2):0);
  ctx.save();ctx.beginPath();ctx.rect(0,0,W,IH);ctx.clip();
  if(sc.img)drawCover(ctx,sc.img,0,0,W,IH,zoom,dir*.35*pp,-.15*pp);else washFallback(ctx,0,0,W,IH,sc.seed,sc.colour);
  if(sc.animated){
    ctx.globalCompositeOperation='soft-light';
    const lx=W*(.15+.7*clamp(pp,0,1)),ly=380+80*Math.sin(pp*3);
    const g=ctx.createRadialGradient(lx,ly,20,lx,ly,760);g.addColorStop(0,'rgba(255,244,214,.75)');g.addColorStop(1,'rgba(255,244,214,0)');
    ctx.fillStyle=g;ctx.fillRect(0,0,W,IH);
    if(sc.colour){ctx.globalAlpha=alpha*.35;const g2=ctx.createLinearGradient(0,0,W,IH);const h=(pp*40)%360;
      g2.addColorStop(0,`hsla(${35+h},55%,62%,.6)`);g2.addColorStop(1,`hsla(${200+h},40%,58%,.4)`);ctx.fillStyle=g2;ctx.fillRect(0,0,W,IH);ctx.globalAlpha=alpha}
    ctx.globalCompositeOperation='source-over';
    const r=rng(sc.seed);
    for(let k=0;k<26;k++){const bx=r()*W,by=r()*IH,sp=20+r()*40;const y=(by-pp*sp*3+IH)%IH;const x=bx+Math.sin(pp*4+k)*14;
      ctx.globalAlpha=alpha*(.18+.25*r());ctx.fillStyle='#FFF8E8';ctx.beginPath();ctx.arc(x,y,2+r()*3,0,Math.PI*2);ctx.fill()}
    ctx.globalAlpha=alpha;
  }
  ctx.restore();
  if(ov){ctx.fillStyle='rgba(241,238,230,.27)';ctx.fillRect(0,0,W,IH);
    const fg=ctx.createLinearGradient(0,IH-900,0,IH);fg.addColorStop(0,'rgba(241,238,230,0)');fg.addColorStop(1,'rgba(241,238,230,.82)');ctx.fillStyle=fg;ctx.fillRect(0,IH-900,W,900)}
  else{const fg=ctx.createLinearGradient(0,IH-220,0,IH);fg.addColorStop(0,'rgba(241,238,230,0)');fg.addColorStop(1,POST.paper);ctx.fillStyle=fg;ctx.fillRect(0,IH-220,W,220)}
  if(P.film.showText&&sc.text){
    const ta=clamp((p-.14)/.12,0,1)*clamp((1.0-p)/.1+.0001,0,1);
    ctx.globalAlpha=alpha*ta;ctx.fillStyle=POST.ink;ctx.textAlign='center';
    const ft=fitText(ctx,sc.text,900,[64,58,52,46]);ctx.font=`400 ${ft.size}px ${HAND}`;
    let y=(ov?1390:1490)+(ft.lines.length<2?40:0)+(1-ta)*14;for(const l of ft.lines.slice(0,3)){ctx.fillText(l,540,y);y+=ft.size*1.34}
  }
  ctx.restore();
}

/* ambient sound: generated, off by default */
function makeAmbient(kind){
  const ac=new (window.AudioContext||window.webkitAudioContext)();
  const len=ac.sampleRate*3,buf=ac.createBuffer(1,len,ac.sampleRate),d=buf.getChannelData(0);let last=0;
  for(let i=0;i<len;i++){const w=Math.random()*2-1;last=(last+.02*w)/1.02;d[i]=kind==='rain'?w*.35:last*3.2}
  const src=ac.createBufferSource();src.buffer=buf;src.loop=true;
  const f=ac.createBiquadFilter();f.type=kind==='rain'?'highpass':kind==='wind'?'bandpass':'lowpass';f.frequency.value=kind==='rain'?2400:kind==='wind'?500:380;f.Q.value=kind==='wind'?.8:.5;
  const g=ac.createGain();g.gain.value=0;src.connect(f);f.connect(g);
  if(kind==='wind'){const lfo=ac.createOscillator();lfo.frequency.value=.13;const lg=ac.createGain();lg.gain.value=260;lfo.connect(lg);lg.connect(f.frequency);lfo.start()}
  return {ac,src,g,start(dur){src.start();g.gain.setValueAtTime(0,ac.currentTime);g.gain.linearRampToValueAtTime(.16,ac.currentTime+1.5);g.gain.setValueAtTime(.16,ac.currentTime+Math.max(1.6,dur-1.6));g.gain.linearRampToValueAtTime(0,ac.currentTime+dur)},stop(){try{src.stop()}catch{}ac.close()}};
}

/* ============ views ============ */
const STEPS=[['add','1. Write letter'],['review','2. Story understanding'],['styles','3. Visual interpretations'],['shape','4. Shape postcards'],['visuals','5. Choose visuals'],['export','6. Export']];
function stepAllowed(v){
  if(!P)return v==='add';
  if(v==='add')return true;
  if(v==='review')return !!P.interp;
  if(v==='styles')return P.interpConfirmed || !!P.interp;
  if(v==='shape')return P.interpConfirmed&&P.slides.length>0;
  if(v==='visuals'||v==='export')return P.interpConfirmed&&P.slides.length>0;
  return true;
}
function render(){
  if(!ME){$('#app').innerHTML=vLogin();return}
  if(!P)P=newProject();
  const app=$('#app');const focusId=document.activeElement?.id;
  const idx=STEPS.findIndex(s=>s[0]===S.view);
  app.innerHTML=`
<header class="top"><div class="top-in">
  <p class="mark">Sama Letters to Stories<small>${esc(P.title||'Untitled story')}${P.isExample?' (example)':''}</small></p>
  <div class="top-actions">
    <span class="savestate" id="savestate">${esc(S.saveState)}</span>
    <button class="btn q sm" data-act="letter" ${P.letter.trim()?'':'disabled'}>Original letter</button>
    <button class="btn q sm" data-act="drawer">Your stories</button>
    ${PERSONAL()?'':`<button class="iconbtn" data-act="logout" title="Signed in as ${esc(ME.email)}">Sign out</button>`}
  </div></div>
  <nav class="route" aria-label="Steps"><ol>${STEPS.map(([k,l],i)=>`<li class="${k===S.view?'cur':i<idx?'done':''}"><button data-act="go" data-v="${k}" ${stepAllowed(k)?'':'disabled'} ${k===S.view?'aria-current="step"':''}><span class="dot">${i+1}</span>${l}</button></li>`).join('')}</ol></nav>
</header>
<main id="main">
${S.health?.aiStandIn?`<div class="note warn"><b>No AI model is connected.</b> A scripted stand-in is answering, so readings and postcards won’t match your letter. Add a free GROQ_API_KEY to .env and restart.</div>`:''}
${S.health&&S.health.gpu==='fake'?`<div class="note">Pictures and films are placeholders until a GPU is connected (GPU_BACKEND in .env; see docs/FREE_GPU.md). Everything else works.</div>`:''}
${P.isExample?`<div class="note example"><b>Example story.</b> This letter and everyone in it are invented to show how the studio works. It is not a real Sama story and makes no claims about Sama’s impact.</div>`:''}
${({add:vAdd,review:vReview,styles:vStyles,shape:vShape,visuals:vVisuals,export:vExport})[S.view]()}
</main>
${S.letterOpen?vLetter():''}
${S.drawer?vDrawer():''}
${S.modal?vModal():''}`;
  hydrate();
  if(focusId&&document.getElementById(focusId))document.getElementById(focusId).focus();
}

function vAdd(){
  const ph=Object.entries(P.photoMeta);
  return `<h1>Begin with the letter</h1>
<p class="lede">Paste or write a letter, memory or reflection, as long as it needs to be. The studio reads it first and shows you what it understood before making anything.</p>
<div class="add-grid">
  <div class="letterpad">
    <label for="f-title" class="sr-only">Title</label>
    <input type="text" id="f-title" class="title-in" data-bind="title" placeholder="Title (optional)" value="${esc(P.title)}">
    <label for="f-letter" class="sr-only">Letter</label>
    <textarea id="f-letter" class="lined" data-bind="letter" placeholder="Dear …">${esc(P.letter)}</textarea>
    <div class="lettermeta"><span id="wc">${words(P.letter)} words</span><span>Stays private to you</span></div>
  </div>
  <div>
    <div class="panel">
      <div class="two">
        <div><label for="f-date">Date <span class="opt">(optional)</span></label><input type="text" id="f-date" data-bind="date" placeholder="March 2026" value="${esc(P.date)}"></div>
        <div><label for="f-loc">Location <span class="opt">(optional)</span></label><input type="text" id="f-loc" data-bind="location" placeholder="A town or region" value="${esc(P.location)}"></div>
      </div>
      <p class="help">Prefer a town or region over an exact address. Date and location appear on the postmark.</p>
      <label for="f-ctx">Context <span class="opt">(optional)</span></label>
      <textarea id="f-ctx" rows="2" data-bind="context" placeholder="Who wrote this, and when?">${esc(P.context)}</textarea>
      <label for="f-aud">Who will see it?</label>
      <select id="f-aud" data-bind="audience">${Object.entries(AUDIENCES).map(([k,v])=>`<option value="${k}" ${P.audience===k?'selected':''}>${v}</option>`).join('')}</select>
      <label for="f-tone">Emotional tone</label>
      <select id="f-tone" data-bind="tone">${TONES.map(([k,v])=>`<option value="${k}" ${(P.tone||'')===k?'selected':''}>${v}</option>`).join('')}</select>
      <p class="help">A direction, not a filter: the story still only carries feelings the letter holds.</p>
      <label for="f-people">People in this letter <span class="opt">(optional)</span></label>
      <textarea id="f-people" rows="2" data-bind="people" placeholder="For example: Meera, a small child; Kavita, who wrote this; her grandmother">${esc(P.people||'')}</textarea>
      <label for="f-sens">Sensitive details <span class="opt">(optional)</span></label>
      <textarea id="f-sens" rows="3" data-bind="sensitivity" placeholder="For example: don’t name the child; keep the village unnamed.">${esc(P.sensitivity)}</textarea>
    </div>
    <div class="panel">
      <p class="lbl">Photographs <span class="opt">(optional)</span></p>
      <p class="help">Only add photos you have permission to use. You’ll record who gave permission, and blur faces or details, before anything is uploaded. Location and camera data are removed, photos are stored privately, and they’re deleted automatically after the story is approved. They’re never used to train models.</p>
      <div class="photos">${ph.map(([id,m])=>photoCard(id,m)).join('')}</div>
      <button class="drop" data-act="addphoto" id="dropzone" style="margin-top:12px">Add photos (drop them here or choose files)</button>
      <button class="btn q sm" data-act="addvideo" style="margin-top:8px">Add a short video clip</button>
      <p class="help">Videos are cut to 20 seconds, their sound and location data are removed, and in the film they play with a soft painterly overlay. Faces in a video can’t be blurred, so use a photo for anyone who shouldn’t be recognisable.</p>
    </div>
  </div>
</div>
<div class="actions">
  <button class="btn q" data-act="manualinterp" ${P.letter.trim()?'':'disabled'}>Write the understanding myself</button>
  <button class="btn" data-act="understand" ${P.letter.trim()&&!S.busy.interp?'':'disabled'}>${S.busy.interp?'Reading…':P.interp?'Read the letter again':'Read the story'}</button>
  ${P.interp?`<button class="btn q" data-act="go" data-v="review">Review the story</button>`:''}
</div>
${S.busy.interp?`<p class="busy" style="justify-content:flex-end;display:flex">Reading the whole letter. This can take up to a minute.</p>`:''}`;
}
function photoCard(id,m){
  const here=PIX.has(id);
  return `<div class="photo">
  ${here?`<canvas data-photo="${id}" width="176" height="176" aria-label="${esc(m.caption||m.name)}"></canvas>`:`<div style="width:88px;height:88px;border:1px dashed var(--line);border-radius:3px;display:grid;place-items:center;font-size:12px;text-align:center;color:var(--ink-2)">${m.assetId?'Loading…':'Deleted after approval'}</div>`}
  <div>
    <b style="font-weight:500">${m.videoAssetId?'Video: ':''}${esc(m.caption||m.name||'Photo')}</b>
    <p class="help" style="margin:2px 0 4px">${m.permission?`Permission from ${esc(m.permissionFrom||'(not named)')}${m.permissionAt?', recorded '+fmtDate(m.permissionAt):''}.`:'Permission not recorded: this photo can’t be used.'}
    ${m.vulnerable?(m.guardianConsent?' Guardian consent recorded.':' <b>Needs guardian consent.</b>'):''}
    ${m.blurs?.length?` ${m.blurs.length} area${m.blurs.length===1?'':'s'} blurred.`:''}
    ${m.expiresAt?` Deleted on ${fmtDate(m.expiresAt)}.`:''}</p>
    <div class="row">
      <button class="iconbtn" data-act="editphoto" data-pid="${id}">Edit consent</button>
      ${m.videoAssetId?'':`<button class="iconbtn" data-act="blur" data-pid="${id}" ${here?'':'disabled'}>Blur faces or details</button>`}
      <button class="iconbtn" data-act="rmphoto" data-pid="${id}">Remove</button>
    </div>
  </div></div>`;
}
function vReview(){
  const i=P.interp||{};const list=a=>(a||[]).join('\n');
  return `<h1>What the letter is about</h1>
<p class="lede">Check this before any postcards are made. Correct anything that’s off: everything after this step follows what you confirm here.</p>
${(i.questions||[]).length?`<div class="note warn"><b>Open questions.</b><ul style="margin:6px 0 0;padding-left:20px">${i.questions.map(q=>`<li>${esc(q)}</li>`).join('')}</ul>
<label for="i-ans">Your answers <span class="opt">(or leave blank to keep these details out)</span></label><textarea id="i-ans" rows="2" data-bind="answers">${esc(P.answers)}</textarea></div>`:''}
<div class="interp">
  <div class="wide centre"><label for="i-centre">The human story at its centre</label><textarea id="i-centre" data-ibind="centre">${esc(i.centre)}</textarea></div>
  <div><label for="i-pov">Whose point of view</label><textarea id="i-pov" data-ibind="point_of_view">${esc(i.point_of_view)}</textarea></div>
  <div><label for="i-tone">Emotional tone</label><textarea id="i-tone" data-ibind="tone">${esc(i.tone)}</textarea></div>
  <div><label for="i-key">The key moment</label><textarea id="i-key" data-ibind="key_moment">${esc(i.key_moment)}</textarea></div>
  <div><label for="i-change">What changed or was discovered</label><textarea id="i-change" data-ibind="change">${esc(i.change)}</textarea></div>
  <div class="wide"><label for="i-hl">The moments that carry the story <span class="opt">(4 to 7, in order; the postcards are built around these)</span></label><textarea id="i-hl" rows="6" data-ilist="highlights">${esc(list(i.highlights))}</textarea><p class="help">One per line. Write moments, not labels: “she steps into the green”, not “first painting experience”.</p></div>
  <div class="wide"><label for="i-carry">The feeling to carry forward</label><textarea id="i-carry" data-ibind="carry_forward">${esc(i.carry_forward)}</textarea></div>
  <div><label for="i-acc">Details that must stay accurate</label><textarea id="i-acc" rows="6" data-ilist="must_stay_accurate">${esc(list(i.must_stay_accurate))}</textarea><p class="help">One per line.</p></div>
  <div><label for="i-priv">Keep private or leave out</label><textarea id="i-priv" rows="6" data-ilist="keep_private">${esc(list(i.keep_private))}</textarea><p class="help">One per line. These are excluded from every postcard and checked again before export.</p></div>
  <div class="wide"><label for="i-cont">Visual continuity <span class="opt">(people, clothing, objects, places as the letter describes them)</span></label><textarea id="i-cont" data-ibind="continuity">${esc(i.continuity)}</textarea></div>
</div>
<div class="actions">
  <button class="btn q" data-act="go" data-v="add">Back to the letter</button>
  <button class="btn q" data-act="understand" ${S.busy.interp?'disabled':''}>Read again</button>
  <button class="btn" data-act="confirm" ${S.busy.styles||S.busy.cards?'disabled':''}>${S.busy.styles?'Proposing interpretations…':(P.interpretations&&P.interpretations.length)?'View 3 visual interpretations':'This is right. Propose 3 visual interpretations'}</button>
</div>
${S.busy.styles?`<p class="busy" style="display:flex;justify-content:flex-end">The AI is understanding the story’s emotional character and crafting three visual interpretations…</p>`:''}
${S.busy.cards?`<p class="busy" style="display:flex;justify-content:flex-end">Writing the postcard sequence from your confirmed understanding.</p>`:''}`;
}

function vStyles(){
  const interps = P.interpretations || [];
  const em = P.interp?.emotional_character || {};
  const emChars = [
    ['childhood_wonder', 'Childhood wonder'],
    ['nostalgia', 'Nostalgia'],
    ['love_and_motherhood', 'Love & motherhood'],
    ['travel_and_exploration', 'Travel & exploration'],
    ['personal_growth', 'Personal growth'],
    ['nature_and_discovery', 'Nature & discovery']
  ];
  const maxScore = Math.max(...emChars.map(([k]) => Number(em[k] || 0)), 0.1);

  return `<h1>Three ways to tell this story</h1>
<p class="lede">The studio understood your letter’s soul and proposed three visual interpretations. Each is a different emotional lens, not a colour swap. Choose how you want to tell this story.</p>

<div class="row" style="align-items:center;margin-bottom:12px">
  <span class="small muted"><b>Emotional character</b></span>
  <span class="spacer"></span>
  <label class="pencil-toggle"><input type="checkbox" data-act="togglepencil" ${P.pencil?'checked':''}> Soft black-and-white sketch</label>
  <button class="btn q sm" data-act="reinterp" ${S.busy.styles?'disabled':''}>${S.busy.styles?'Proposing…':'Propose interpretations again'}</button>
</div>

<div class="em-chart">
  ${emChars.map(([k, label]) => {
    const sc = Number(em[k] || 0);
    const pct = Math.round((sc / (maxScore || 1)) * 100);
    const isTop = sc === maxScore && sc > 0;
    return `<div class="em-bar">
      <div class="em-track"><div class="em-fill ${isTop ? 'top' : ''}" style="height:${Math.max(6, pct)}%"></div></div>
      <span>${label}</span>
      <small style="color:${isTop ? 'var(--moss)' : 'var(--ink-2)'}">${sc > 1 ? sc.toFixed(0) : (sc * 10).toFixed(0)}/10</small>
    </div>`;
  }).join('')}
</div>

${S.busy.styles ? `<p class="busy" style="margin:20px 0">Crafting three visual interpretations with distinct styles and emotional arcs…</p>` : ''}

${!interps.length && !S.busy.styles ? `<div class="note">No interpretations generated yet. Click below to propose three visual interpretations from the confirmed understanding.</div>
<div class="actions"><button class="btn" data-act="reinterp">Propose 3 visual interpretations</button></div>` : ''}

<div class="interp-grid">
  ${interps.map((it, idx) => {
    const st = STYLES[it.style] || {name: it.style, emotion: ''};
    const isSel = P.style === it.style;
    const kindClass = (it.kind || (idx === 0 ? 'best fit' : idx === 1 ? 'second reading' : 'surprise')).toLowerCase().replace(/\s+/g, '-');
    const p1 = (it.preview && it.preview[0]) || {};
    const p2 = (it.preview && it.preview[1]) || {};
    return `<article class="interp-tile ${isSel ? 'selected' : ''}">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <span class="interp-badge ${kindClass}">${esc(it.kind || (idx === 0 ? 'Best fit' : idx === 1 ? 'Second reading' : 'Surprise'))}</span>
        <span class="interp-style">${esc(st.name)}</span>
      </div>
      <h2 class="interp-title">${esc(it.title || 'Untitled lens')}</h2>
      <p class="interp-lens">${esc(it.lens || '')}</p>
      <div class="interp-why">${esc(it.why_this_letter || it.why || '')}</div>
      ${it.motif ? `<div class="interp-motif"><b>Recurring thread:</b> ${esc(it.motif)}</div>` : ''}
      <div class="interp-preview">
        <div style="font-size:11px;font-weight:600;text-transform:uppercase;color:var(--ink-2);margin-bottom:4px">Opening Postcards Preview</div>
        ${p1.line ? `<div class="interp-preview-line">1. “${esc(p1.line)}”</div>` : ''}
        ${p1.sketch ? `<div class="interp-preview-sketch">${esc(p1.sketch)}</div>` : ''}
        ${p2.line ? `<div class="interp-preview-line" style="margin-top:6px">2. “${esc(p2.line)}”</div>` : ''}
      </div>
      <div class="actions" style="margin-top:auto;padding-top:10px">
        <button class="btn ${isSel ? '' : 'q'}" data-act="chooseinterp" data-style="${esc(it.style)}" ${S.busy.cards ? 'disabled' : ''}>
          ${S.busy.cards && isSel ? 'Writing postcards…' : 'Tell it this way →'}
        </button>
      </div>
    </article>`;
  }).join('')}
</div>

<div class="actions" style="margin-top:30px">
  <button class="btn q" data-act="go" data-v="review">Back to story understanding</button>
  ${P.slides.length ? `<button class="btn" data-act="go" data-v="shape">Continue to postcards (${P.slides.length}) →</button>` : ''}
</div>`;
}

function vShape(){
  const n=P.slides.length;
  return `<h1>Shape the postcards</h1>
<p class="lede">One or two lines each, in the writer’s voice. Every card shows the passage it came from, so you can always trace it back to the letter.</p>
<div class="row" style="margin-bottom:14px;padding:10px 14px;background:var(--sheet);border:1px solid var(--line);border-radius:6px">
  <span>Style: <b>${STYLES[P.style]?.name || P.style}</b> (${STYLES[P.style]?.emotion || ''}) ${P.pencil?'· Soft pencil sketch':''}</span>
  <span class="spacer"></span>
  <button class="btn q sm" data-act="go" data-v="styles">Change style / interpretation</button>
  <label class="pencil-toggle" style="margin-left:8px"><input type="checkbox" data-act="togglepencil" ${P.pencil?'checked':''}> Pencil sketch</label>
</div>
<div class="row" style="margin-bottom:16px">
  ${true?`<button class="btn q sm" data-act="regencards" ${S.busy.cards?'disabled':''}>${S.busy.cards?'Writing…':'Write the sequence again'}</button>
  <button class="btn q sm" data-act="check" ${S.busy.check||!n?'disabled':''}>${S.busy.check?'Checking…':'Check against the letter'}</button>`:''}
  <span class="spacer"></span>
  <span class="small muted">${n} postcard${n===1?'':'s'}${n&&(n<5||n>8)?' · aim for 5 to 8':''}</span>
</div>
${S.seqNote?`<div class="note">${esc(S.seqNote)}</div>`:''}
${!n?`<div class="note">No postcards yet. ${true?'Write the sequence from your confirmed understanding, or add cards by hand.':'Add cards by hand.'}</div>`:''}
<div class="cards">${P.slides.map((s,i)=>shapeCard(s,i,n)).join('')}</div>
<div class="actions">
  <button class="btn q" data-act="addslide" ${n>=8?'disabled':''}>Add a postcard</button>
  <span class="spacer"></span>
  <button class="btn" data-act="go" data-v="visuals" ${n?'':'disabled'}>Choose the visuals</button>
</div>`;
}
function localFlags(sl){
  const f=[];const L=normq(P.letter);
  if(!sl.text.trim())f.push('This postcard has no words yet.');
  if(sl.source.trim()&&!L.includes(normq(sl.source)))f.push('The quoted passage isn’t found word for word in the letter. Check it or choose the passage again.');
  if(!sl.source.trim())f.push('No passage from the letter is linked to this card.');
  const nums=(sl.text.match(/\d[\d,.]*/g)||[]).filter(x=>!P.letter.includes(x));
  if(nums.length)f.push(`Contains ${nums.join(', ')}, which isn’t in the letter.`);
  for(const p of (P.interp?.keep_private||[])){const k=normq(p).split(' ').filter(w=>w.length>4&&/^[a-z]/.test(w));
    const cap=(p.match(/\b[A-Z][a-z]{2,}/g)||[]).filter(w=>!['The','Their','His','Her','Keep','Leave','Don','Any'].includes(w));
    if(cap.some(w=>sl.text.includes(w)))f.push(`Mentions “${cap.find(w=>sl.text.includes(w))}”, which you marked to keep private.`)}
  if(measureLines(sl.text).over)f.push('Too long to fit on two lines. Shorten it.');
  return f;
}
function shapeCard(s,i,n){
  const flags=localFlags(s);const busy=S.busy[s.id];
  return `<article class="pc ${S.sel===s.id?'sel':''}" data-sid="${s.id}">
  <div><canvas class="thumb" data-thumb="${s.id}" width="540" height="675" aria-label="Preview of postcard ${i+1}"></canvas></div>
  <div>
    <div class="pc-head"><span class="n">Postcard ${i+1} of ${n}</span>
      <button class="iconbtn" data-act="up" data-sid="${s.id}" ${i===0?'disabled':''} aria-label="Move earlier">Move up</button>
      <button class="iconbtn" data-act="down" data-sid="${s.id}" ${i===n-1?'disabled':''} aria-label="Move later">Move down</button>
      ${true?`<button class="iconbtn" data-act="rewrite" data-sid="${s.id}" ${busy?'disabled':''}>New wording</button>`:''}
      <button class="iconbtn" data-act="rmslide" data-sid="${s.id}">Remove</button>
    </div>
    ${busy?`<p class="busy">${esc(busy)}</p>`:''}
    <label for="t-${s.id}">Words on the postcard</label>
    <textarea id="t-${s.id}" class="words" data-sbind="text" data-sid="${s.id}" rows="2">${esc(s.text)}</textarea>
    <div class="linecount" data-lc="${s.id}"></div>
    <details ${s.source?'':'open'}><summary>From the letter</summary>
      ${s.source?`<blockquote class="src">${esc(s.source)}</blockquote><button class="iconbtn" data-act="showsrc" data-sid="${s.id}" style="margin-top:4px">Show in the letter</button>`:''}
      <label for="src-${s.id}">Passage this card comes from</label><textarea id="src-${s.id}" rows="2" data-sbind="source" data-sid="${s.id}">${esc(s.source)}</textarea>
    </details>
    <label for="v-${s.id}">Picture</label>
    <textarea id="v-${s.id}" rows="2" data-sbind="visual" data-sid="${s.id}" placeholder="What should the picture show? Tie it to a real detail.">${esc(s.visual)}</textarea>
    <label for="w-${s.id}">Why this moment belongs <span class="opt">(optional note)</span></label>
    <input type="text" id="w-${s.id}" data-sbind="why" data-sid="${s.id}" value="${esc(s.why)}">
    <div class="flags">${flags.map(f=>`<div class="flag">${esc(f)}</div>`).join('')}
      ${s.checks?(s.checks.ok?`<div class="flag good">Checked against the letter: faithful.</div>`:`<div class="flag"><b>Check:</b> ${esc(s.checks.issue)}${s.checks.suggestion?`<br><i>Suggested:</i> ${esc(s.checks.suggestion)} <button class="iconbtn" data-act="usesugg" data-sid="${s.id}">Use this</button>`:''}</div>`):''}
    </div>
  </div></article>`;
}

function modeState(s,mode){
  const m=s.photoId?P.photoMeta[s.photoId]:null;
  if(mode==='original'||mode==='painted'){
    if(!s.photoId||!m)return {off:true,why:'Choose a photo first'};
    if(!m.assetId)return {off:true,why:'This photo was deleted'};
    if(!m.permission)return {off:true,why:'Record permission in step 1'};
    if(m.vulnerable&&!m.guardianConsent)return {off:true,why:'Record guardian consent in step 1'};
    if(m.videoAssetId&&m.vulnerable&&!m.identifiableOk)return {off:true,why:'Videos can’t be blurred: needs explicit permission'};
    if(m.vulnerable&&!m.identifiableOk){
      if(mode==='original')return {off:true,why:'Needs explicit permission to show them identifiably'};
      if(!(m.blurs||[]).length)return {off:true,why:'Blur faces first, or record explicit permission'};
    }
  }
  return {off:false,why:''};
}
function vVisuals(){
  const usable=Object.keys(P.photoMeta);
  const missing=P.slides.filter(s=>s.mode!=='original'&&!s.imageAssetId&&!modeState(s,s.mode).off).length;
  const running=activeJobs().filter(j=>j.kind==='picture').length;
  return `<h1>Choose the visuals</h1>
<p class="lede">Pick a treatment for each postcard on its own. One drawing style runs through the whole story; colour appears only on cards where it carries a real moment.</p>
<fieldset style="border:0;padding:0;margin:0"><legend class="lbl">Drawing style for the whole story</legend>
<div class="styles">${Object.entries(STYLES).filter(([k])=>!['pencil','ink','watercolor','painterly','oil'].includes(k)).map(([k,v])=>`<label class="stylecard"><input type="radio" name="style" value="${k}" data-act="style" ${P.style===k?'checked':''}><b>${v.name}</b><span>${v.emotion} · ${v.hint}</span></label>`).join('')}</div></fieldset>
<div style="margin:10px 0"><label class="pencil-toggle"><input type="checkbox" data-gcheck="pencil" ${P.pencil?'checked':''}> <b>Pencil variant:</b> Soft black-and-white sketch (Manisha's original request)</label></div>
${FULL_COLOUR.has(P.style)&&!P.pencil?`<p class="help">This style is richly coloured; check the pencil variant above if you prefer soft black-and-white drawings.</p>`:''}
<fieldset style="border:0;padding:0;margin:10px 0 0"><legend class="lbl">Postcard layout</legend>
<div class="styles">${Object.entries(LAYOUTS).map(([k,v])=>`<label class="stylecard"><input type="radio" name="layout" value="${k}" ${(P.layout||'overlay')===k?'checked':''}><b>${v.name}</b><span>${v.hint}</span></label>`).join('')}</div></fieldset>
<label class="check"><input type="checkbox" data-gcheck="continuity" ${P.continuity?'checked':''}> Keep people, clothing and places consistent across postcards</label>
<label class="check"><input type="checkbox" data-gcheck="allowPhotoToClaude" ${P.allowPhotoToClaude?'checked':''}> When making a picture from a photo, let the AI model see the blurred photo to write a better brief. Off by default.</label>
<div class="note">Artistic transformation alone doesn’t guarantee anonymity: a painted face, a uniform or a recognisable place can still identify someone. Blur faces and details in step 1, or use an illustration, when a less literal picture is safer.</div>
<div class="row" style="margin:14px 0">
  <button class="btn q sm" data-act="illoall" ${!missing?'disabled':''}>${missing?`Make ${missing} missing picture${missing===1?'':'s'}`:'Every picture is made'}</button>
  ${running?`<span class="busy">${running} being made on the GPU</span>`:''}
  <span class="spacer"></span><button class="btn" data-act="go" data-v="export">Preview and export</button>
</div>
<div class="cards">${P.slides.map((s,i)=>visCard(s,i,usable)).join('')}</div>`;
}
function jobLine(j){
  if(!j)return '';
  if(['queued','running','checking'].includes(j.status))return `<span class="busy">${esc(j.status==='queued'?'Waiting for the GPU…':j.message||'Working…')} ${Math.round((j.progress||0)*100)}%</span> <button class="iconbtn" data-act="canceljob" data-jid="${j.id}">Stop</button>`;
  if(j.status==='failed')return `<span class="small" style="color:var(--red)">${esc(j.error||'That didn’t work.')}</span>`;
  return '';
}
function visCard(s,i,photos){
  const j=S.jobs[s.id];const running=j&&['queued','running','checking'].includes(j.status);
  const canMake=s.mode!=='original'&&!modeState(s,s.mode).off;
  const chk=s.imageCheck;
  return `<article class="vis" data-sid="${s.id}">
  <div><canvas class="thumb" data-thumb="${s.id}" width="540" height="675" aria-label="Preview of postcard ${i+1}"></canvas></div>
  <div>
    <div class="pc-head"><span class="n">Postcard ${i+1}</span></div>
    <p style="margin:0 0 6px;font-family:Kalam,'Tiro Devanagari Hindi',cursive;font-size:19px;line-height:1.35">${esc(s.text)}</p>
    <p class="small muted" style="margin:0">${esc(s.visual)}</p>
    ${photos.length?`<label for="ph-${s.id}">Photo or video for this postcard</label><select id="ph-${s.id}" data-sphoto="${s.id}"><option value="">No photo</option>${photos.map(id=>`<option value="${id}" ${s.photoId===id?'selected':''}>${P.photoMeta[id].videoAssetId?'Video: ':''}${esc(P.photoMeta[id].caption||P.photoMeta[id].name)}${P.photoMeta[id].permission?'':' (permission not recorded)'}</option>`).join('')}</select>`:''}
    <fieldset style="border:0;padding:0;margin:0"><legend class="lbl">Treatment</legend><div class="modes">
    ${Object.entries(MODES).map(([k,v])=>{const st=modeState(s,k);return `<label class="mode ${st.off?'off':''}"><input type="radio" name="mode-${s.id}" value="${k}" data-smode="${s.id}" ${s.mode===k?'checked':''} ${st.off?'disabled':''}><span><b>${v.name}</b>${st.off?esc(st.why):v.hint}</span></label>`}).join('')}
    </div></fieldset>
    <label class="check"><input type="checkbox" data-scolour="${s.id}" ${s.colour?'checked':''}> Use colour on this postcard</label>
    <div class="row">
      ${canMake?`<button class="btn q sm" data-act="illo" data-sid="${s.id}" ${running?'disabled':''}>${s.imageAssetId?'Make it again':'Make the picture'}</button>`:''}
      ${jobLine(j)}
      ${!running&&canMake&&!s.imageAssetId?`<span class="small muted">${s.mode==='painted'?'Showing a quick in-browser sketch until the painting is made.':'Not made yet: showing a plain paper wash.'}</span>`:''}
    </div>
    ${chk&&s.imageAssetId?(chk.ok?`<div class="flag good" style="margin-top:8px">Checked by the AI model: shows only what the story supports, no readable text or identifiable faces.</div>`:`<div class="flag" style="margin-top:8px"><b>Didn’t pass its check:</b> ${esc((chk.problems||[]).join('; '))}. Make it again or choose another treatment.</div>`):''}
  </div></article>`;
}
function vExport(){
  const n=P.slides.length;const ok=isApproved();const sub=P.status==='approved'&&!ok;
  const blockers=exportBlockers();const fj=S.jobs.film;const filmRunning=fj&&['queued','running','checking'].includes(fj.status);
  const filmReady=fj&&fj.status==='done'&&fj.resultAssetId;
  return `<h1>Preview and export</h1>
<p class="lede">Swipe through the story as a reader would. Nothing is posted or shared: you approve it, then download the files yourself.</p>
<div class="export-grid">
  <div>
    <div class="carousel" id="carousel" aria-roledescription="carousel" aria-label="Postcard preview">
      <canvas id="carCanvas" width="1080" height="1350" aria-label="Postcard ${S.car+1} of ${n}"></canvas>
      <div class="car-nav">
        <button class="btn q sm" data-act="car" data-d="-1" ${S.car<=0?'disabled':''} aria-label="Previous postcard">Previous</button>
        <div class="dots">${P.slides.map((_,i)=>`<button data-act="cardot" data-i="${i}" aria-label="Postcard ${i+1}" aria-current="${i===S.car}"></button>`).join('')}</div>
        <button class="btn q sm" data-act="car" data-d="1" ${S.car>=n-1?'disabled':''} aria-label="Next postcard">Next</button>
      </div>
      <p class="small muted" style="text-align:center;margin:8px 0 0">Alt text: ${esc(P.slides[S.car]?.visual||'')}</p>
    </div>
    <label class="check" style="margin-top:12px"><input type="checkbox" data-gcheck="stamp" ${P.stamp?'checked':''}> Show the postmark (location and date)</label>
    <label class="check"><input type="checkbox" data-gcheck="showQuote" ${P.showQuote?'checked':''}> Add the letter’s own words under each line, as a small quote</label>
  </div>
  <div>
    <div class="film">
      <h2>Illustrated film</h2>
      ${filmReady?`<video src="/api/assets/${fj.resultAssetId}" controls playsinline style="display:block;width:100%;max-width:270px;margin:0 auto 10px;border-radius:4px;background:#000"></video>`
        :`<canvas id="filmCanvas" width="1080" height="1920" aria-label="Instant film preview"></canvas>
      <div class="row" style="justify-content:center"><button class="btn q sm" data-act="filmplay">${FILM.playing?'Pause':'Play instant preview'}</button></div>`}
      <label for="f-sec">Length: <span id="secv">${P.film.seconds}</span> seconds</label>
      <input type="range" id="f-sec" min="15" max="60" step="1" value="${P.film.seconds}" data-film="seconds">
      <label class="check"><input type="checkbox" data-filmc="showText" ${P.film.showText?'checked':''}> Show the postcard words</label>
      <label class="check"><input type="checkbox" data-filmc="titleCard" ${P.film.titleCard?'checked':''} ${P.title?'':'disabled'}> Open with the title</label>
      <label for="f-look">How the film looks</label>
      <select id="f-look" data-film="look"><option value="postcards" ${P.film.look!=='oil'?'selected':''}>Like the postcards</option><option value="oil" ${P.film.look==='oil'?'selected':''}>Moving oil paintings (every scene repainted in thick, swirling brushstrokes)</option></select>
      <p class="lbl" style="margin-top:14px">Sound</p>
      ${P.film.musicAssetId?`<div class="row"><span class="small">Music: <b>${esc(P.film.musicName||'your track')}</b></span><button class="iconbtn" data-act="rmmusic">Remove</button></div>
        <label for="f-vol">Music volume</label><input type="range" id="f-vol" min="0.1" max="1" step="0.05" value="${P.film.musicVolume||.8}" data-film="musicVolume">`
        :`<button class="btn q sm" data-act="addmusic">Add your own music</button>
      <p class="help">MP3, M4A, WAV, OGG or FLAC, up to 25 MB. Use music you made or have the right to use; Instagram can mute tracks it doesn’t recognise as licensed. It loops if it’s short and fades out at the end.</p>
      <label class="check"><input type="checkbox" data-filmc="sound" ${P.film.sound?'checked':''}> Or add quiet ambient sound</label>
      ${P.film.sound?`<select data-film="soundKind" aria-label="Ambient sound">${[['room','Quiet room'],['wind','Soft wind'],['rain','Light rain']].map(([k,v])=>`<option value="${k}" ${P.film.soundKind===k?'selected':''}>${v}</option>`).join('')}</select>`:''}`}
      <p class="help">The instant preview runs in your browser. The real film is made on the GPU after approval: postcards marked “Animated illustration” become short moving paintings; the others drift slowly.${P.film.look==='oil'?' The oil look repaints every scene first, so it takes longer.':''}</p>
    </div>
    ${PERSONAL()?'':writerPanel()}
    <div class="panel" style="margin-top:16px">
      <p class="lbl">Status <span class="status-pill ${ok?'approved':'draft'}">${ok?'Approved '+fmtDate(P.approvedAt):sub?'Edited since approval':'Draft'}</span></p>
      ${blockers.length?`<div class="note warn"><b>Before approving:</b><ul style="margin:4px 0 0;padding-left:20px">${blockers.map(b=>`<li>${esc(b)}</li>`).join('')}</ul></div>`:''}
      ${ok?`<div class="row"><button class="btn" data-act="exzip">Download all postcards (zip)</button><button class="btn q" data-act="exone">Download this postcard</button></div>
      <div class="row" style="margin-top:10px">
        ${filmReady?`<a class="btn" href="/api/assets/${fj.resultAssetId}?download=1">Download the film (MP4)</a><button class="btn q sm" data-act="exfilm">Make it again</button>`
          :`<button class="btn q" data-act="exfilm" ${filmRunning?'disabled':''}>${filmRunning?'Making the film…':'Make the film'}</button>`}
        ${jobLine(fj)}
      </div>
      <div class="row" style="margin-top:10px"><button class="btn danger sm" data-act="unapprove">Return to draft</button></div>
      <p class="help">Postcards: 1080 × 1350 PNG. Film: 1080 × 1920 H.264 MP4. Every file is freshly drawn, so it carries no photo metadata.</p>`
      :`<button class="btn" data-act="approve" ${blockers.length?'disabled':''}>Approve this version</button>`}
    </div>
  </div>
</div>`;
}
function writerPanel(){
  const wr=P.writerReview||{};const l=wr.latest;
  let state='';
  if(!P.requireWriterReview)state=`<div class="note">Not asked: ${esc(P.writerReviewWaiver||'give a reason below')}</div>`;
  else if(wr.approvedCurrent)state=`<div class="note ok"><b>${esc(l?.writerName||'The writer')} approved these postcards</b>${l?.decidedAt?' on '+fmtDate(l.decidedAt):''}.${l?.note?` They added: “${esc(l.note)}”`:''}</div>`;
  else if(l&&l.status==='changes')state=`<div class="note warn"><b>${esc(l.writerName||'The writer')} asked for changes:</b> “${esc(l.note)}” Make them, then send a new link.</div>`;
  else if(l&&l.status==='pending'&&l.current)state=`<div class="note">Waiting for ${esc(l.writerName||'the writer')} to answer. The link works until ${fmtDate(l.expiresAt)}.</div>`;
  else if(l&&l.status==='approved'&&!l.current)state=`<div class="note warn">The writer approved an earlier version. The postcards have changed since, so they need to see them again.</div>`;
  else if(l&&l.status==='pending'&&!l.current)state=`<div class="note warn">The postcards changed after the link was sent. Send a new link.</div>`;
  return `<div class="panel" style="margin-top:16px">
    <p class="lbl">The writer’s approval</p>
    <p class="help" style="margin-top:0">The person who wrote the letter (or the partner, for a child) sees the postcards through a private link and approves them before anything is exported. No account is needed.</p>
    ${state}
    ${S.reviewLink?`<label for="wr-link">Send this link to the writer</label><div class="row"><input type="text" id="wr-link" readonly value="${esc(S.reviewLink)}" style="flex:1"><button class="btn q sm" data-act="copylink">Copy</button></div>
      <p class="help">Shown once. Share it privately, for example on WhatsApp or by email. The writer can switch the page between English, Hindi and Marathi.</p>`:''}
    ${P.requireWriterReview&&!wr.approvedCurrent?`<div class="row" style="margin-top:10px"><label for="wr-name" class="sr-only">Writer’s name</label><input type="text" id="wr-name" placeholder="Writer’s name (optional)" value="${esc(l?.writerName||'')}" style="flex:1;min-width:160px">
      <label for="wr-lang" class="sr-only">Language of the review page</label>
      <select id="wr-lang" style="width:auto"><option value="">Page language: match the letter</option><option value="en">English</option><option value="hi">हिन्दी (Hindi)</option><option value="mr">मराठी (Marathi)</option></select>
      <button class="btn sm" data-act="createreview">${l?'Send a new link':'Create a review link'}</button>${l?'<button class="btn q sm" data-act="refreshreview">Check for an answer</button>':''}</div>`:''}
    <label class="check"><input type="checkbox" data-waive="1" ${P.requireWriterReview?'':'checked'}> The writer can’t review this story</label>
    ${P.requireWriterReview?'':`<label for="wr-why">Why not? <span class="opt">(recorded with the story)</span></label><textarea id="wr-why" rows="2" data-bind="writerReviewWaiver">${esc(P.writerReviewWaiver||'')}</textarea>`}
  </div>`;
}
function impactPanel(){
  const ok=S.projects.filter(p=>p.status==='approved');const I=S.impact;const j=S.impactJob;
  const running=j&&['queued','running','checking'].includes(j.status);const ready=j&&j.status==='done'&&j.resultAssetId;
  return `<h3 style="margin-top:26px">Impact film</h3>
  <p class="help" style="margin-bottom:10px">One illustrated film from several approved letters: a title card for each, then its key postcards.</p>
  ${ok.length?`<ul class="plist">${ok.map(p=>`<li><label class="check" style="margin:0"><input type="checkbox" data-impactpick="${p.id}" ${I.ids.includes(p.id)?'checked':''}> ${esc(p.title||p.letter||'Untitled story')}</label></li>`).join('')}</ul>
    <label for="im-title">Film title</label><input type="text" id="im-title" data-impact="title" value="${esc(I.title)}" placeholder="For example: A year of letters">
    <label for="im-sec">Length: ${I.seconds} seconds</label><input type="range" id="im-sec" min="20" max="90" step="5" value="${I.seconds}" data-impact="seconds">
    <label for="im-per">Postcards from each letter</label><input type="number" id="im-per" min="1" max="8" value="${I.perStory}" data-impact="perStory">
    <label for="im-look">Look</label><select id="im-look" data-impact="look"><option value="postcards" ${I.look!=='oil'?'selected':''}>Like the postcards</option><option value="oil" ${I.look==='oil'?'selected':''}>Oil paintings (uses each story’s oil film scenes, if made)</option></select>
    <label for="im-lay">Layout</label><select id="im-lay" data-impact="layout">${Object.entries(LAYOUTS).map(([k,v])=>`<option value="${k}" ${I.layout===k?'selected':''}>${v.name}</option>`).join('')}</select>
    <label class="check"><input type="checkbox" data-impact="music" ${I.music?'checked':''}> Use the music from the first chosen story that has some</label>
    <div class="row" style="margin-top:10px"><button class="btn sm" data-act="makeimpact" ${I.ids.length&&!running?'':'disabled'}>${running?'Making the film…':'Make the impact film'}</button>
    ${ready?`<a class="btn q sm" href="/api/assets/${j.resultAssetId}?download=1">Download (MP4)</a>`:''}</div>
    ${jobLine(j)}${ready?`<video src="/api/assets/${j.resultAssetId}" controls playsinline style="display:block;width:100%;max-width:240px;margin:10px 0;border-radius:4px;background:#000"></video>`:''}`
  :'<p class="muted small">Approve at least one story to make an impact film.</p>'}`;
}
let impactTimer=null;
async function pollImpact(){
  clearTimeout(impactTimer);
  try{const list=await api('GET','/api/impact/jobs');S.impactJob=list[0]||null;if(S.drawer)softRender()}catch{}
  if(S.impactJob&&['queued','running','checking'].includes(S.impactJob.status))impactTimer=setTimeout(pollImpact,3000);
}
async function makeImpact(){
  const I=S.impact;
  try{S.impactJob=await api('POST','/api/impact',{projectIds:S.projects.filter(p=>I.ids.includes(p.id)).map(p=>p.id),title:I.title,seconds:I.seconds,perStory:I.perStory,look:I.look,layout:I.layout,music:I.music});render();pollImpact()}
  catch(e){toast(e.message)}
}
async function uploadMusic(file){
  if(!file)return;
  try{await ensureSaved();const fd=new FormData();fd.append('file',file,file.name);toast('Adding the music…');
    adopt(await api('POST',`/api/projects/${P.id}/music`,fd,{form:true}));render()}catch(e){toast(e.message)}
}
function exportBlockers(){
  const b=[...(P.blockers||[])];
  P.slides.forEach((s,i)=>{if((s.mode==='original'||s.mode==='painted')&&modeState(s,s.mode).off){const m=`Postcard ${i+1}: ${modeState(s,s.mode).why.toLowerCase()}.`;if(!b.includes(m))b.push(m)}});
  if(S.dirty)b.push('Saving your latest changes…');
  return b;
}
function vLetter(){
  const sel=P.slides.find(s=>s.id===S.sel);
  return `<div class="scrim" data-act="closeletter"></div><aside class="drawer right" role="dialog" aria-label="Original letter">
  <div class="drawer-h"><h2>Original letter</h2><button class="btn q sm" data-act="closeletter">Close</button></div>
  <div class="drawer-b"><p class="small muted">Marked passages are the ones postcards draw from${sel?`; postcard ${P.slides.indexOf(sel)+1} is highlighted`:''}.</p>
  <div class="letter-text">${highlightLetter()}</div></div></aside>`;
}
function highlightLetter(){
  const text=P.letter,low=text.toLowerCase();const ranges=[];
  P.slides.forEach((s,i)=>{const q=(s.source||'').trim();if(!q)return;
    let at=low.indexOf(q.toLowerCase());
    if(at<0){const head=q.split(/\s+/).slice(0,5).join(' ').toLowerCase();at=head.length>8?low.indexOf(head):-1;if(at>=0)ranges.push({a:at,b:at+head.length,i,id:s.id});return}
    ranges.push({a:at,b:at+q.length,i,id:s.id})});
  ranges.sort((x,y)=>x.a-y.a);let out='',pos=0;
  for(const r of ranges){if(r.a<pos)continue;out+=esc(text.slice(pos,r.a))+`<mark class="${r.id===S.sel?'hot':''}" ${r.id===S.sel?'id="hotmark"':''}>${esc(text.slice(r.a,r.b))}<sup>${r.i+1}</sup></mark>`;pos=r.b}
  return out+esc(text.slice(pos));
}
function vDrawer(){
  const mine=S.projects;
  return `<div class="scrim" data-act="closedrawer"></div><aside class="drawer left" role="dialog" aria-label="Your stories">
  <div class="drawer-h"><h2>Your stories</h2><button class="btn q sm" data-act="closedrawer">Close</button></div>
  <div class="drawer-b">
    <button class="btn" data-act="newstory" style="width:100%">Start a new story</button>
    <p class="help" style="margin:8px 0 18px">${PERSONAL()?'Stories are saved on this computer only.':'Stories are saved privately for Sama staff. Every open, approval, download and deletion is logged.'}</p>
    ${mine.length?`<ul class="plist">${mine.map(p=>`<li><div class="t"><b>${esc(p.title||p.letter||'Untitled story')}</b><span>${p.isExample?'Example · ':''}${p.status==='approved'?'Approved':'Draft'}, ${p.slidesN} postcards, ${fmtDate(p.updatedAt)}</span></div>
      <button class="btn q sm" data-act="openstory" data-id="${p.id}" ${p.id===P.id?'disabled':''}>${p.id===P.id?'Open now':'Open'}</button>
      <button class="iconbtn" data-act="delstory" data-id="${p.id}" aria-label="Delete ${esc(p.title||'story')}">Delete</button></li>`).join('')}</ul>`:'<p class="muted">No saved stories yet.</p>'}
    ${impactPanel()}
    <h3 style="margin-top:26px">Example stories</h3>
    <p class="help" style="margin-bottom:10px">Invented letters that show how the studio works. They aren’t real Sama stories.</p>
    <ul class="plist">${EXAMPLES.map(e=>`<li><div class="t"><b>${esc(e.title)}</b><span>${esc(e.context)}</span></div><button class="btn q sm" data-act="example" data-k="${e.key}">Open a copy</button></li>`).join('')}</ul>
  </div></aside>`;
}
function vLogin(){
  return `<main style="max-width:420px;padding-top:60px"><h1>Sama Letters to Stories</h1>
  <p class="lede">Sign in to work on stories.${S.signupMode?' Ask an administrator for the sign-up code.':''}</p>
  <form id="authform" class="panel" style="padding:4px 18px 18px">
    <label for="a-email">Email</label><input type="text" id="a-email" autocomplete="email" required>
    <label for="a-pw">Password</label><input type="password" id="a-pw" autocomplete="${S.signupMode?'new-password':'current-password'}" required>
    ${S.signupMode?`<p class="help">At least 10 characters.</p><label for="a-name">Your name</label><input type="text" id="a-name"><label for="a-code">Sign-up code</label><input type="text" id="a-code">`:''}
    <div class="row" style="margin-top:16px"><button class="btn" type="submit">${S.signupMode?'Create account':'Sign in'}</button><span class="spacer"></span>
    <button class="iconbtn" type="button" data-act="togglesignup">${S.signupMode?'I have an account':'Create an account'}</button></div>
    ${S.authErr?`<div class="note warn">${esc(S.authErr)}</div>`:''}
  </form></main>`;
}
function photoForm(m,prefix){
  return `<label for="${prefix}cap">What does this photo show?</label><input type="text" id="${prefix}cap" data-pf="caption" value="${esc(m.caption)}">
  <label class="check"><input type="checkbox" data-pf="permission" ${m.permission?'checked':''}> I have permission to use this photo for Sama’s stories</label>
  <div class="two"><div><label for="${prefix}from">Permission given by</label><input type="text" id="${prefix}from" data-pf="permissionFrom" placeholder="Name and role" value="${esc(m.permissionFrom)}"></div>
  <div><label for="${prefix}scope">For what use</label><input type="text" id="${prefix}scope" data-pf="permissionScope" placeholder="e.g. social media, 2026" value="${esc(m.permissionScope)}"></div></div>
  <label class="check"><input type="checkbox" data-pf="vulnerable" ${m.vulnerable?'checked':''}> It shows a child or someone who may be vulnerable</label>
  ${m.vulnerable?`<label class="check"><input type="checkbox" data-pf="guardianConsent" ${m.guardianConsent?'checked':''}> A parent or guardian has consented</label>
  <label class="check"><input type="checkbox" data-pf="identifiableOk" ${m.identifiableOk?'checked':''}> They have explicitly agreed to be shown identifiably</label>`:''}`;
}
function vModal(){
  const m=S.modal;
  const wrap=(inner)=>`<div class="modal" role="dialog" aria-modal="true" aria-labelledby="mh"><div class="scrim" data-act="closemodal"></div><div class="modal-box">${inner}</div></div>`;
  if(m.type==='photo'){
    const ph=m.pending?S.pendingPhotos[m.i]:m.draft;
    const total=m.pending?S.pendingPhotos.length:1;
    const canBlur=m.pending||ORIG.has(m.pid)||PIX.has(m.pid);
    return wrap(`<h2 id="mh">${m.pending?`Add photo${total>1?` ${m.i+1} of ${total}`:''}`:'Photo consent'}</h2>
    ${canBlur&&m.pending?`<p class="small muted" style="margin:0">Drag across faces, name tags, signs or anything else that could identify someone. Blurs are applied in your browser before the photo is uploaded.</p>
    <div class="blurstage"><canvas id="blurCanvas"></canvas></div><div class="row"><button class="btn q sm" data-act="blurundo">Undo last blur</button><button class="btn q sm" data-act="blurclear">Clear blurs</button></div>`:''}
    ${photoForm(ph,'pf-')}
    <div class="note warn" id="blurwarn" ${ph.vulnerable&&!ph.identifiableOk&&!(ph.blurs||[]).length?'':'hidden'}>Without explicit permission, blur this person’s face before the photo can be painted or shown.</div>
    <div class="row" style="justify-content:flex-end;margin-top:14px">
      <button class="btn q" data-act="${m.pending?'skipphoto':'closemodal'}">${m.pending?'Don’t add this photo':'Cancel'}</button>
      <button class="btn" data-act="${m.pending?'savephoto':'saveconsent'}" ${ph.permission&&ph.permissionFrom.trim()&&(!ph.vulnerable||ph.guardianConsent)?'':'disabled'}>${m.pending?'Upload photo':'Save consent'}</button>
    </div>
    <p class="help">Permission and the name of who gave it are required. A child’s photo also needs a guardian’s consent.</p>`);
  }
  if(m.type==='blur')return wrap(`<h2 id="mh">Blur faces or details</h2><p class="small muted" style="margin:0">Drag across anything that could identify someone. ${ORIG.has(m.pid)?'':'Earlier blurs are permanent: only the blurred copy is stored.'} The re-blurred photo replaces the stored one, and any painting made from it is cleared.</p>
    <div class="blurstage"><canvas id="blurCanvas"></canvas></div>
    <div class="row"><button class="btn q sm" data-act="blurundo">Undo last</button>${ORIG.has(m.pid)?'<button class="btn q sm" data-act="blurclear">Clear all</button>':''}<span class="spacer"></span><button class="btn q" data-act="closemodal">Cancel</button><button class="btn" data-act="saveblur">Save blurs</button></div>`);
  if(m.type==='video'){const d=m.draft;const ok=d.permission&&d.permissionFrom.trim()&&(!d.vulnerable||(d.guardianConsent&&d.identifiableOk));
    return wrap(`<h2 id="mh">Add a video clip</h2>
    <video src="${m.url}" muted playsinline controls style="width:100%;max-height:260px;background:#000;border-radius:4px"></video>
    ${photoForm(d,'vf-')}
    <div class="note warn" ${d.vulnerable&&!(d.guardianConsent&&d.identifiableOk)?'':'hidden'} id="vidwarn">Faces in a video can’t be blurred. A child or vulnerable person needs a guardian’s consent and explicit permission to be shown; otherwise use a photo and blur it.</div>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn q" data-act="closemodal">Cancel</button>
    <button class="btn" data-act="savevideo" ${ok?'':'disabled'}>Upload video</button></div>
    <p class="help">Only the first 20 seconds are kept. Sound and location data are removed.</p>`)}
  if(m.type==='confirm')return wrap(`<h2 id="mh">${esc(m.title)}</h2><p>${esc(m.body)}</p><div class="row" style="justify-content:flex-end"><button class="btn q" data-act="closemodal">Cancel</button><button class="btn" data-act="modalok">${esc(m.ok)}</button></div>`);
  if(m.type==='approve'){const c=S.approveChecks;const items=[['read','I’ve read every postcard against the original letter.'],['consent','Everyone shown has given permission, or can’t be identified.'],['private','Nothing marked private is included in the words, pictures or postmark.'],['claims','The story makes no claim the letter doesn’t support.']];
    return wrap(`<h2 id="mh">Approve this version</h2><p class="small muted">Approval unlocks downloads and the film, and is recorded with your name. Any later edit returns the story to draft.</p>
    ${items.map(([k,t])=>`<label class="check"><input type="checkbox" data-appr="${k}" ${c[k]?'checked':''}> ${t}</label>`).join('')}
    <div class="row" style="justify-content:flex-end;margin-top:12px"><button class="btn q" data-act="closemodal">Cancel</button><button class="btn" data-act="doapprove" ${items.every(([k])=>c[k])?'':'disabled'}>Approve</button></div>`)}
  return '';
}

/* ============ after-render work ============ */
const FILM={playing:false,recording:false,progress:0,t:0,raf:0,scenes:null,amb:null};
function hydrate(){
  $$('canvas[data-photo]').forEach(c=>{const src=photoSource(c.dataset.photo);if(!src)return;const x=c.getContext('2d');x.fillStyle='#ddd';x.fillRect(0,0,176,176);drawCover(x,src,0,0,176,176)});
  const n=P.slides.length;
  $$('canvas[data-thumb]').forEach(c=>{const i=P.slides.findIndex(s=>s.id===c.dataset.thumb);if(i>=0)paintThumb(c,P.slides[i],i,n)});
  $$('[data-lc]').forEach(el=>{const s=P.slides.find(x=>x.id===el.dataset.lc);if(s)lineHint(el,s)});
  if(S.view==='export'){
    S.car=clamp(S.car,0,Math.max(0,n-1));
    const cc=$('#carCanvas');if(cc&&P.slides[S.car])renderPostcard(P.slides[S.car],S.car,n).then(r=>{cc.getContext('2d').drawImage(r.canvas,0,0)});
    prepFilm();
    const car=$('#carousel');let sx=null;
    if(car){car.addEventListener('pointerdown',e=>{sx=e.clientX});car.addEventListener('pointerup',e=>{if(sx==null)return;const dx=e.clientX-sx;sx=null;if(Math.abs(dx)>40)moveCar(dx<0?1:-1)})}
  }
  if(S.modal?.type==='blur'||(S.modal?.type==='photo'&&S.modal.pending))setupBlur();
  const dz=$('#dropzone');
  if(dz){dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('over')});dz.addEventListener('dragleave',()=>dz.classList.remove('over'));
    dz.addEventListener('drop',e=>{e.preventDefault();dz.classList.remove('over');addPhotos([...e.dataTransfer.files])})}
  if(S.letterOpen)$('#hotmark')?.scrollIntoView({block:'center'});
}
function lineHint(el,s){const m=measureLines(s.text);el.textContent=m.over?`${m.lines.length} lines: too long for a postcard`:`${m.lines.length||0} of 2 lines`;el.classList.toggle('over',m.over)}
function moveCar(d){const n=P.slides.length;const v=clamp(S.car+d,0,n-1);if(v!==S.car){S.car=v;render()}}
async function prepFilm(){
  const fc=$('#filmCanvas');if(!fc)return;
  FILM.scenes=await buildScenes();await fontsReady();
  const tm=filmTiming(FILM.scenes.length);
  drawFilm(fc.getContext('2d'),FILM.playing?FILM.t:Math.min(tm.T-1.2,tm.title+tm.dur*.5),FILM.scenes,tm);
}
function playPreview(){
  const fc=$('#filmCanvas');if(!fc||!FILM.scenes)return;
  if(FILM.playing){FILM.playing=false;cancelAnimationFrame(FILM.raf);FILM.amb?.stop();FILM.amb=null;render();return}
  FILM.playing=true;const tm=filmTiming(FILM.scenes.length);const t0=performance.now()-FILM.t*1000;
  if(P.film.musicAssetId){try{const au=new Audio('/api/assets/'+P.film.musicAssetId);au.volume=P.film.musicVolume||.8;au.currentTime=FILM.t;au.play().catch(()=>{});FILM.amb={stop(){au.pause()}}}catch{}}
  else if(P.film.sound){try{FILM.amb=makeAmbient(P.film.soundKind);FILM.amb.start(tm.T-FILM.t)}catch{}}
  const btn=$('[data-act="filmplay"]');if(btn)btn.textContent='Pause';
  const loop=()=>{const c=$('#filmCanvas');if(!c||!FILM.playing){FILM.playing=false;FILM.amb?.stop();FILM.amb=null;return}
    FILM.t=(performance.now()-t0)/1000;if(FILM.t>=tm.T){FILM.t=0;FILM.playing=false;FILM.amb?.stop();FILM.amb=null;const b=$('[data-act="filmplay"]');if(b)b.textContent='Play preview';return}
    drawFilm(c.getContext('2d'),FILM.t,FILM.scenes,tm);FILM.raf=requestAnimationFrame(loop)};
  FILM.raf=requestAnimationFrame(loop);
}

/* ============ actions ============ */
const slideById=id=>P.slides.find(s=>s.id===id);

async function doUnderstand(){const r=await aiCall('/understand','interp');if(r){S.view='review';render()}}
async function doInterpretations(){
  S.busy.styles=true;render();
  try{
    await ensureSaved();
    const r=await api('POST',`/api/projects/${P.id}/interpretations`);
    adopt(r);
    S.view='styles';render();
  }catch(e){toast(e.message)}
  finally{delete S.busy.styles;render()}
}
async function doPostcards(chosenStyle){
  const st = chosenStyle || P.style || 'storybook';
  P.style = st;
  const r=await aiCall('/postcards','cards',{style: st, pencil: !!P.pencil});
  if(r){S.seqNote='';S.view='shape';render()}
}
async function doRewrite(id){S.busy[id]='Finding new wording…';await aiCall(`/slides/${id}/rewrite`,id)}
async function doCheck(){
  const r=await aiCall('/check','check');if(!r)return;
  S.seqNote=r.sequenceNote?'On the sequence: '+r.sequenceNote:'';
  const bad=P.slides.filter(s=>s.checks&&!s.checks.ok).length;
  toast(bad?`${bad} postcard${bad===1?'':'s'} need${bad===1?'s':''} a look.`:'Every postcard stays faithful to the letter.');render();
}
async function doIlloAll(){
  for(const s of P.slides){if(s.mode!=='original'&&!s.imageAssetId&&!modeState(s,s.mode).off&&!S.jobs[s.id]?.status?.match(/queued|running|checking/))await makePicture(s.id)}
}

/* downloads: files are drawn fresh in the browser, so they carry no metadata */
const slug=s=>(String(s||'story').toLowerCase().normalize('NFKD').replace(/[^\w\s-]/g,'').trim().replace(/\s+/g,'-').slice(0,40)||'story');
function downloadBlob(blob,name){const u=URL.createObjectURL(blob);const a=document.createElement('a');a.href=u;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),4000)}
async function exportOne(){
  if(!isApproved())return;const i=S.car;const r=await renderPostcard(P.slides[i],i,P.slides.length);
  downloadBlob(await canvasBlob(r.canvas),`${slug(P.title)}-${String(i+1).padStart(2,'0')}.png`);
}
async function exportZip(){
  if(!isApproved())return;
  if(!window.JSZip){toast('The zip tool didn’t load. Download postcards one at a time instead.');return}
  toast('Preparing postcards…');const zip=new JSZip();const n=P.slides.length;
  let md=`# ${P.title||'Untitled story'}\n\n${[P.location,P.date].filter(Boolean).join(', ')}\n\nApproved ${fmtDate(P.approvedAt)}. Postcards are 1080 × 1350 PNG, in order.\n\n`;
  for(let i=0;i<n;i++){const s=P.slides[i];const r=await renderPostcard(s,i,n);const name=`${String(i+1).padStart(2,'0')}.png`;
    zip.file(name,await canvasBlob(r.canvas));
    md+=`## ${i+1}. ${name}\n\n**Words:** ${s.text}\n\n**Alt text:** ${s.visual}\n\n**From the letter:** “${s.source}”\n\n`}
  zip.file('story.md',md);
  downloadBlob(await zip.generateAsync({type:'blob'}),`${slug(P.title)}-postcards.zip`);
}

/* blur editor: works on the unblurred original while it's in this tab, else on the stored blurred copy */
function setupBlur(){
  const m=S.modal;const cv=$('#blurCanvas');if(!cv)return;
  let base,rects;
  if(m.type==='photo'){const ph=S.pendingPhotos[m.i];base=ph.canvas;rects=ph.blurs}
  else{base=ORIG.get(m.pid)||PIX.get(m.pid);rects=m.draftBlurs}
  if(!base)return;
  const s=Math.min(1,900/Math.max(base.width,base.height));cv.width=base.width*s;cv.height=base.height*s;
  const draw=(tmp)=>{const src=blurCanvas(base,rects);const x=cv.getContext('2d');x.drawImage(src,0,0,cv.width,cv.height);
    x.strokeStyle='#2F5D9C';x.lineWidth=2;x.setLineDash([6,4]);for(const b of [...rects,...(tmp?[tmp]:[])])x.strokeRect(b.x*cv.width,b.y*cv.height,b.w*cv.width,b.h*cv.height)};
  draw();let st=null;
  const pos=e=>{const r=cv.getBoundingClientRect();return {x:clamp((e.clientX-r.left)/r.width,0,1),y:clamp((e.clientY-r.top)/r.height,0,1)}};
  cv.onpointerdown=e=>{cv.setPointerCapture(e.pointerId);st=pos(e)};
  cv.onpointermove=e=>{if(!st)return;const p=pos(e);draw({x:Math.min(st.x,p.x),y:Math.min(st.y,p.y),w:Math.abs(p.x-st.x),h:Math.abs(p.y-st.y)})};
  cv.onpointerup=e=>{if(!st)return;const p=pos(e);const b={x:Math.min(st.x,p.x),y:Math.min(st.y,p.y),w:Math.abs(p.x-st.x),h:Math.abs(p.y-st.y)};st=null;
    if(b.w>.01&&b.h>.01)rects.push(b);draw();if(m.type==='photo')refreshPhotoButtons()};
  m.redraw=draw;m.rects=rects;
}
function refreshPhotoButtons(){
  const m=S.modal;const ph=m.pending?S.pendingPhotos[m.i]:m.draft;
  const w=$('#blurwarn');if(w)w.hidden=!(ph.vulnerable&&!ph.identifiableOk&&!(ph.blurs||[]).length);
  const b=$('[data-act="savephoto"],[data-act="saveconsent"]');if(b)b.disabled=!(ph.permission&&ph.permissionFrom.trim()&&(!ph.vulnerable||ph.guardianConsent));
  const v=$('[data-act="savevideo"]');if(v){const ok=ph.permission&&ph.permissionFrom.trim()&&(!ph.vulnerable||(ph.guardianConsent&&ph.identifiableOk));v.disabled=!ok;const w2=$('#vidwarn');if(w2)w2.hidden=!(ph.vulnerable&&!(ph.guardianConsent&&ph.identifiableOk))}
}
function nextPending(){const m=S.modal;if(m.i+1<S.pendingPhotos.length){m.i++;render()}else{S.modal=null;S.pendingPhotos=[];render()}}

async function openStory(id){
  S.reviewLink=null;await saveNow();
  try{adopt(await api('GET','/api/projects/'+id));PIX.clear();ORIG.clear();CACHE.clear();S.jobs={};
    for(const ph of P.photos)if(ph.assetId)loadPhoto(ph);
    S.view=P.slides.length?'shape':P.interp?'review':'add';S.drawer=false;S.saveState='Saved';render();pollJobs()}
  catch(e){toast(e.message)}
}

/* ============ events ============ */
document.addEventListener('click',async e=>{
  const t=e.target.closest('[data-act]');if(!t||t.disabled)return;
  const a=t.dataset.act,sid=t.dataset.sid;
  if(a==='style')return;
  switch(a){
    case 'go':if(t.dataset.v!=='add'&&S.dirty)await saveNow();S.view=t.dataset.v;window.scrollTo(0,0);render();break;
    case 'letter':S.letterOpen=true;render();break;
    case 'closeletter':S.letterOpen=false;render();break;
    case 'drawer':S.drawer=true;await loadProjects();render();pollImpact();break;
    case 'closedrawer':S.drawer=false;render();break;
    case 'logout':await saveNow();await api('POST','/api/auth/logout').catch(()=>{});ME=null;P=null;render();break;
    case 'togglesignup':S.signupMode=!S.signupMode;S.authErr='';render();break;
    case 'newstory':S.reviewLink=null;await saveNow();P=newProject();PIX.clear();ORIG.clear();CACHE.clear();S.jobs={};S.view='add';S.drawer=false;S.saveState='';render();break;
    case 'example':await saveNow();openExample(EXAMPLES.find(x=>x.key===t.dataset.k));break;
    case 'openstory':openStory(t.dataset.id);break;
    case 'delstory':{const id=t.dataset.id;const p=S.projects.find(x=>x.id===id);
      S.modal={type:'confirm',title:'Delete this story?',body:`“${p?.title||'Untitled story'}” will be removed with its letter, postcards, photos, pictures and film. This can’t be undone.`,ok:'Delete story',
        run:async()=>{try{await api('DELETE','/api/projects/'+id);S.projects=S.projects.filter(x=>x.id!==id);if(P.id===id){P=newProject();PIX.clear();S.view='add'}toast('Story deleted.')}catch(e){toast(e.message)}}};render();break}
    case 'closemodal':S.modal=null;render();break;
    case 'modalok':{const run=S.modal.run;S.modal=null;render();await run();render();break}
    case 'addphoto':$('#photoInput').click();break;
    case 'addvideo':$('#videoInput').click();break;
    case 'savevideo':{const m=S.modal;t.disabled=true;t.textContent='Uploading… (long clips take a moment)';
      try{await ensureSaved();const fd=new FormData();fd.append('file',m.file,m.file.name);fd.append('meta',JSON.stringify(consentOf(m.draft)));
        adopt(await api('POST',`/api/projects/${P.id}/videos`,fd,{form:true}));URL.revokeObjectURL(m.url);S.modal=null;toast('Video added.');render()}
      catch(err){toast(err.message);t.disabled=false;t.textContent='Upload video'}break}
    case 'skipphoto':nextPending();break;
    case 'savephoto':{const ph=S.pendingPhotos[S.modal.i];t.disabled=true;t.textContent='Uploading…';
      try{await uploadPending(ph);toast('Photo added.');nextPending()}catch(err){toast(err.message);t.disabled=false;t.textContent='Upload photo'}break}
    case 'editphoto':{const m=P.photoMeta[t.dataset.pid];S.modal={type:'photo',pending:false,pid:m.id,draft:{...consentOf(m)}};render();break}
    case 'saveconsent':{const m=S.modal;try{adopt(await api('PATCH','/api/photos/'+m.pid,m.draft));S.modal=null;toast('Consent saved.');render()}catch(err){toast(err.message)}break}
    case 'rmphoto':{const id=t.dataset.pid;S.modal={type:'confirm',title:'Remove this photo?',body:'It will be deleted from storage and from any postcard using it. Those postcards switch to an illustration.',ok:'Remove photo',
        run:async()=>{try{adopt(await api('DELETE','/api/photos/'+id));PIX.delete(id);ORIG.delete(id);clearPhotoCache(id)}catch(err){toast(err.message)}}};render();break}
    case 'blur':{const m=P.photoMeta[t.dataset.pid];S.modal={type:'blur',pid:m.id,draftBlurs:ORIG.has(m.id)?[...(m.blurs||[])]:[]};render();break}
    case 'blurundo':{S.modal.rects?.pop();S.modal.redraw?.();break}
    case 'blurclear':{if(S.modal.rects)S.modal.rects.length=0;S.modal.redraw?.();break}
    case 'saveblur':{const m=S.modal;const meta=P.photoMeta[m.pid];const base=ORIG.get(m.pid)||PIX.get(m.pid);
      const all=ORIG.has(m.pid)?m.draftBlurs:[...(meta.blurs||[]),...m.draftBlurs];
      const blurred=blurCanvas(base,m.draftBlurs);
      const fd=new FormData();fd.append('file',await canvasBlob(blurred,'image/jpeg',.92),'photo.jpg');fd.append('meta',JSON.stringify({...consentOf(meta),blurs:all}));
      try{adopt(await api('PUT',`/api/photos/${m.pid}/file`,fd,{form:true}));PIX.set(m.pid,blurred);clearPhotoCache(m.pid);S.modal=null;toast('Blurs saved. Paintings made from this photo were cleared.');render()}
      catch(err){toast(err.message)}break}
    case 'understand':doUnderstand();break;
    case 'manualinterp':P.interp=P.interp||{centre:'',point_of_view:'',tone:'',key_moment:'',change:'',carry_forward:'',highlights:[],must_stay_accurate:[],keep_private:[],continuity:'',questions:[]};S.view='review';touch({render:true});break;
    case 'confirm':
      if(!P.interp?.centre?.trim() && !P.interp?.emotional_centre?.trim()){toast('Describe the human story at the centre before going on.');$('#i-centre')?.focus();break}
      P.interpConfirmed=true;touch();await saveNow();
      if(!P.interpretations || !P.interpretations.length)doInterpretations();else{S.view='styles';render()}
      break;
    case 'reinterp':doInterpretations();break;
    case 'chooseinterp':
      P.style=t.dataset.style;touch();await saveNow();
      doPostcards(t.dataset.style);break;
    case 'togglepencil':
      P.pencil=!P.pencil;touch({render:true});await saveNow();
      toast(P.pencil?'Soft pencil sketch mode enabled.':'Original style colours enabled.');break;
    case 'regencards':S.modal={type:'confirm',title:'Write the sequence again?',body:'This replaces all current postcards, including your edits and pictures.',ok:'Replace postcards',run:doPostcards};render();break;
    case 'check':doCheck();break;
    case 'addslide':P.slides.push(newSlide());touch({render:true});break;
    case 'rmslide':{const i=P.slides.findIndex(s=>s.id===sid);S.modal={type:'confirm',title:`Remove postcard ${i+1}?`,body:'Its words and picture will be removed.',ok:'Remove postcard',run:async()=>{P.slides=P.slides.filter(s=>s.id!==sid);touch()}};render();break}
    case 'up':case 'down':{const i=P.slides.findIndex(s=>s.id===sid),j=a==='up'?i-1:i+1;if(j<0||j>=P.slides.length)break;[P.slides[i],P.slides[j]]=[P.slides[j],P.slides[i]];touch({render:true});break}
    case 'rewrite':doRewrite(sid);break;
    case 'usesugg':{const s=slideById(sid);if(s?.checks?.suggestion){s.text=s.checks.suggestion;s.checks=null;touch({render:true})}break}
    case 'showsrc':S.sel=sid;S.letterOpen=true;render();break;
    case 'illo':makePicture(sid);break;
    case 'illoall':doIlloAll();break;
    case 'canceljob':{const j=[...Object.values(S.jobs),S.impactJob].find(x=>x&&x.id===t.dataset.jid);if(j){await cancelJob(j);pollImpact()}break}
    case 'car':moveCar(Number(t.dataset.d));break;
    case 'cardot':S.car=Number(t.dataset.i);render();break;
    case 'filmplay':playPreview();break;
    case 'approve':await saveNow();S.approveChecks={};S.modal={type:'approve'};render();break;
    case 'doapprove':try{adopt(await api('POST',`/api/projects/${P.id}/approve`,S.approveChecks));S.modal=null;toast('Approved. You can now download the files and make the film.')}
      catch(err){toast(err.data?.detail?.blockers?.join(' ')||err.message)}render();break;
    case 'unapprove':try{adopt(await api('POST',`/api/projects/${P.id}/unapprove`))}catch(err){toast(err.message)}render();break;
    case 'createreview':try{await ensureSaved();const r=await api('POST',`/api/projects/${P.id}/reviews`,{writerName:$('#wr-name')?.value||'',language:$('#wr-lang')?.value||null});S.reviewLink=r.url;adopt(r.project);render()}catch(err){toast(err.message)}break;
    case 'copylink':try{await navigator.clipboard.writeText(S.reviewLink);toast('Link copied.')}catch{$('#wr-link')?.select();toast('Select the link and copy it.')}break;
    case 'refreshreview':try{adopt(await api('GET','/api/projects/'+P.id));render();toast(P.writerReview?.approvedCurrent?'The writer approved.':'No new answer yet.')}catch(err){toast(err.message)}break;
    case 'exone':exportOne();break;
    case 'exzip':exportZip();break;
    case 'exfilm':makeFilm();break;
    case 'addmusic':$('#musicInput').click();break;
    case 'rmmusic':try{adopt(await api('DELETE',`/api/projects/${P.id}/music`));render()}catch(err){toast(err.message)}break;
    case 'makeimpact':makeImpact();break;
  }
});
document.addEventListener('submit',async e=>{
  if(e.target.id!=='authform')return;e.preventDefault();
  const email=$('#a-email').value.trim(),password=$('#a-pw').value;
  try{
    ME=S.signupMode?await api('POST','/api/auth/signup',{email,password,name:$('#a-name')?.value||'',code:$('#a-code')?.value||''})
                   :await api('POST','/api/auth/login',{email,password});
    S.authErr='';await start();
  }catch(err){S.authErr=err.message;render()}
});
document.addEventListener('input',e=>{
  const t=e.target;
  if(t.dataset.pf){const m=S.modal;const ph=m.pending?S.pendingPhotos[m.i]:m.draft;ph[t.dataset.pf]=t.value;refreshPhotoButtons();return}
  if(t.dataset.impact&&t.type==='text'){S.impact[t.dataset.impact]=t.value;return}
  if(t.dataset.bind){P[t.dataset.bind]=t.value;if(t.dataset.bind==='letter'){const w=$('#wc');if(w)w.textContent=words(t.value)+' words';const b=$('[data-act="understand"]');if(b)b.disabled=!t.value.trim()||S.busy.interp;const m=$('[data-act="manualinterp"]');if(m)m.disabled=!t.value.trim()}
    touch();return}
  if(t.dataset.ibind){P.interp[t.dataset.ibind]=t.value;touch();return}
  if(t.dataset.ilist){P.interp[t.dataset.ilist]=t.value.split('\n').map(x=>x.trim()).filter(Boolean);touch();return}
  if(t.dataset.sbind){const s=slideById(t.dataset.sid);if(!s)return;s[t.dataset.sbind]=t.value;if(t.dataset.sbind==='text'){s.checks=null;const lc=$(`[data-lc="${s.id}"]`);if(lc)lineHint(lc,s)}
    touch();clearTimeout(thumbT);thumbT=setTimeout(()=>{const c=$(`canvas[data-thumb="${s.id}"]`);const i=P.slides.indexOf(s);if(c&&i>=0)paintThumb(c,s,i,P.slides.length)},350);return}
  if(t.dataset.film==='seconds'){P.film.seconds=Number(t.value);const v=$('#secv');if(v)v.textContent=t.value;touch();FILM.t=0;prepFilm();return}
});
let thumbT=null;
document.addEventListener('change',e=>{
  const t=e.target;
  if(t.id==='photoInput'){addPhotos([...t.files]);t.value='';return}
  if(t.dataset.pf&&t.type==='checkbox'){const m=S.modal;const ph=m.pending?S.pendingPhotos[m.i]:m.draft;ph[t.dataset.pf]=t.checked;
    if(t.dataset.pf==='vulnerable'&&!t.checked){ph.guardianConsent=false;ph.identifiableOk=false}render();return}
  if(t.name==='style'){P.style=t.value;touch({render:true});return}
  if(t.name==='layout'){P.layout=t.value;touch({render:true});return}
  if(t.id==='musicInput'){uploadMusic(t.files[0]);t.value='';return}
  if(t.id==='videoInput'){const f=t.files[0];t.value='';if(!f)return;
    if(f.size>200*1024*1024){toast('That video is too large (200 MB at most).');return}
    S.modal={type:'video',file:f,url:URL.createObjectURL(f),draft:{caption:'',permission:false,permissionFrom:'',permissionScope:'',vulnerable:false,guardianConsent:false,identifiableOk:false,blurs:[]}};render();return}
  if(t.dataset.impact){S.impact[t.dataset.impact]=t.type==='checkbox'?t.checked:t.type==='range'||t.type==='number'?Number(t.value):t.value;if(t.type!=='text')render();return}
  if(t.dataset.impactpick){const id=t.dataset.impactpick;S.impact.ids=t.checked?[...new Set([...S.impact.ids,id])]:S.impact.ids.filter(x=>x!==id);render();return}
  if(t.dataset.gcheck){
    P[t.dataset.gcheck]=t.checked;touch({render:true});
    if(t.dataset.gcheck==='pencil'){saveNow();toast(t.checked?'Soft pencil sketch mode enabled.':'Original style colours enabled.')}
    return;
  }
  if(t.dataset.waive){P.requireWriterReview=!t.checked;touch({render:true});return}
  if(t.dataset.sphoto){const s=slideById(t.dataset.sphoto);s.photoId=t.value||null;s.imageAssetId=s.mode==='painted'?null:s.imageAssetId;if((s.mode==='original'||s.mode==='painted')&&modeState(s,s.mode).off)s.mode='illustration';touch({render:true});return}
  if(t.dataset.smode){const s=slideById(t.dataset.smode);s.mode=t.value;touch({render:true});return}
  if(t.dataset.scolour){const s=slideById(t.dataset.scolour);s.colour=t.checked;touch({render:true});return}
  if(t.dataset.filmc){P.film[t.dataset.filmc]=t.checked;touch({render:true});return}
  if(t.dataset.film==='soundKind'){P.film.soundKind=t.value;touch();return}
  if(t.dataset.film==='look'){P.film.look=t.value;touch({render:true});return}
  if(t.dataset.film==='musicVolume'){P.film.musicVolume=Number(t.value);touch();return}
  if(t.dataset.appr){S.approveChecks[t.dataset.appr]=t.checked;const b=$('[data-act="doapprove"]');if(b)b.disabled=!['read','consent','private','claims'].every(k=>S.approveChecks[k]);return}
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){if(S.modal){S.modal=null;render()}else if(S.letterOpen||S.drawer){S.letterOpen=false;S.drawer=false;render()}}
  if(S.view==='export'&&!S.modal&&!/input|textarea|select/i.test(document.activeElement?.tagName||'')){if(e.key==='ArrowRight')moveCar(1);if(e.key==='ArrowLeft')moveCar(-1)}
});
window.addEventListener('beforeunload',e=>{if(S.dirty){saveNow();e.preventDefault()}});

/* ============ start ============ */
async function start(){
  await loadProjects();
  if(S.projects.length)await openStory(S.projects[0].id);else{P=newProject();render()}
}
(async()=>{
  try{S.health=await (await fetch('/api/health')).json()}catch{}
  try{ME=await api('GET','/api/auth/me')}catch{ME=null}
  if(ME)await start();else render();
})();
