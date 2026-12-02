/* =====================================================================
   Option D, shared clickable prototype for the research app.
   ALL CONTENT IS INVENTED SAMPLE DATA. Quotes, figures and source names
   are made up for this prototype; route and peak names are real.

   Each variant page sets window.D_VARIANT = {id:'d1'|'d2'|'d3', ...}
   before loading this file. The only difference between variants is
   where the pipeline sits (see plMode()).
   ===================================================================== */
(function(){
'use strict';
const V = {id:'final', tag:'D · final'};
const RID = 'italy/dolomites/tre-cime-di-lavaredo-a1b2';
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const K = k => `<span class="k">${k}</span>`;
const T = n => `data-test="${n}"`;
const A = (a,v) => `data-a="${a}"${v!==undefined?` data-v="${v}"`:''}`;

/* =========================== SAMPLE DATA =========================== */
const INBOX = [
  {id:'survey',  stage:'Survey',  screen:'survey',  t:'Approve 9 leads', d:'2 added by Dan · 3 books to buy', u:180, unit:'pages', who:'Survey agent', run:'survey-1'},
  {id:'recipe',  stage:'Capture', screen:'capture', cap:'recipe', t:'Check recipe: local blog A', d:'3 sample pages captured · 1 issue', u:61, unit:'pages', who:'Recipe agent', run:'recipe-2'},
  {id:'queue',   stage:'Capture', screen:'capture', cap:'queue', t:'Confirm search queue', d:'about 84 searches of 300 left this month', u:28, unit:'routes', who:'Roster', run:'roster-1'},
  {id:'match',   stage:'Match',   screen:'match',   t:'Confirm 5 groups, map 1 by hand', d:'1 group below the threshold', u:7, unit:'drafts', who:'Matching agent', run:'match-1'},
  {id:'review',  stage:'Review',  screen:'review',  t:'Review Spigolo Giallo', d:'3 disagreements · descent incomplete', u:1, unit:'route', who:'Draft', run:'normalise-2'},
  {id:'publish', stage:'Publish', screen:'publish', pub:'cr', t:'Publish Cassin-Ratti v1', d:'review finished by Dan', u:1, unit:'route', who:'Dan', run:'review-3'},
];
const RESEARCHES = [
  {id:'tre-cime', area:'Dolomites', n:'Tre Cime di Lavaredo', m:'6 decisions waiting', code:'a1b2'},
  {id:'mournes', area:'N. Ireland', n:'Mourne Mountains', m:'2 waiting', code:'c7e0'},
  {id:'puig', area:'Spain', n:'Puig Campana', m:'queue paused', code:'f3d9'},
];

const LEADS = [
  {g:'Databases', items:[
    {n:'database 1', d:'routes and coordinates', l:'en', pm:'allowed', r:'copyrighted', st:'approved'},
    {n:'database 2', d:'community route wiki', l:'de', pm:'allowed', r:'open licence', st:'approved'},
    {n:'database 3', d:'Italian crag index', l:'it', pm:'ask', r:'copyrighted', st:'parked', note:'Contact recorded: site form (sample)'},
    {n:'OpenStreetMap extract', d:'footpaths, huts, parking', l:'—', pm:'allowed', r:'open licence', st:'approved'}]},
  {g:'Websites', items:[
    {n:'local blog A', d:'trip reports, 61 posts tagged “vie lunghe”', l:'it', pm:'allowed', r:'copyrighted', st:'found'},
    {n:'hut website', d:'Rifugio Lavaredo, access notes', l:'it', pm:'allowed', r:'copyrighted', st:'found'},
    {n:'guide office site', d:'route sheets, 12 pages', l:'de', pm:'ask', r:'copyrighted', st:'found'},
    {n:'climbing forum', d:'condition threads', l:'it', pm:'blocked', r:'copyrighted', st:'found', note:'robots.txt disallows /threads'}]},
  {g:'Social', items:[
    {n:'video channel', d:'3 ascent videos of Spigolo Giallo', l:'it', pm:'allowed', r:'copyrighted', st:'found'},
    {n:'photo account', d:'abseil anchors, 2024', l:'en', pm:'allowed', r:'copyrighted', st:'found'}]},
  {g:'Search results', items:[
    {n:'search: “Gelbe Kante Abstieg”', d:'9 results, 4 new domains', l:'de', pm:'allowed', r:'copyrighted', st:'found'},
    {n:'search: “Spigolo Giallo discesa”', d:'11 results, 3 new domains', l:'it', pm:'allowed', r:'copyrighted', st:'approved'}]},
  {g:'Books owned', items:[
    {n:'guidebook A', d:'photos of pages 108–131, taken by Michel', l:'de', pm:'allowed', r:'own copy', st:'captured'}]},
  {g:'Books to buy', items:[
    {n:'guidebook B', d:'Tre Cime selection, 2019 · about €24', l:'it', pm:'allowed', r:'copyrighted', st:'found', book:{ed:'2019, 2nd edition', price:'€24', covers:11, desc:8, only:2, note:'in print'}},
    {n:'guidebook C', d:'Dolomites east, 2022 edition · about €32', l:'it', pm:'allowed', r:'copyrighted', st:'found', book:{ed:'2022', price:'€32', covers:19, desc:15, only:4, note:'in print'}},
    {n:'guidebook D', d:'Classic climbs of the eastern Alps, 2015 · about €38', l:'en', pm:'allowed', r:'copyrighted', st:'found', book:{ed:'2015', price:'€38', covers:5, desc:3, only:0, note:'out of print · second-hand only'}}]},
  {g:'Uploads', items:[
    {n:'descent sketch', d:'Dan, drawn after a 2019 ascent', l:'en', pm:'allowed', r:'own', st:'captured'},
    {n:'car park photo', d:'Dan, ticket machine sign', l:'en', pm:'allowed', r:'own', st:'approved'}]}
];
const FLAT = LEADS.flatMap(g => g.items.map(i => ({...i, g:g.g})));
const permLabel = {allowed:'allowed', ask:'ask first', blocked:'blocked'};

const ROUTES = [
  {n:'Spigolo Giallo', c:'Cima Piccola', g:'VI', p:14, s:4, mp:1, x:566, y:268, draft:'In review · 3 disagreements', rev:true},
  {n:'Via Normale', c:'Cima Piccola', g:'III', p:8, s:3, mp:1, x:540, y:262, draft:'Matched · waiting for normalise'},
  {n:'Innerkofler', c:'Cima Piccola', g:'IV', p:9, s:2, mp:1, x:582, y:220},
  {n:'Comici-Dimai', c:'Cima Grande', g:'VII-', p:17, s:5, mp:1, x:452, y:174, draft:'Match waiting for a person'},
  {n:'Via Normale', c:'Cima Grande', g:'III', p:10, s:4, mp:1, x:440, y:262, draft:'Match waiting for a person'},
  {n:'Dülfer', c:'Cima Grande', g:'V+', p:10, s:3, mp:1, x:472, y:258, draft:'Match waiting for a person'},
  {n:'Spigolo Dibona', c:'Cima Grande', g:'V', p:16, s:3, mp:1, x:498, y:212, draft:'Mapping by hand needed'},
  {n:'Direttissima', c:'Cima Grande', g:'VIII', p:19, s:2, mp:1, x:428, y:182},
  {n:'Cassin-Ratti', c:'Cima Ovest', g:'VIII-', p:22, s:4, mp:1, x:330, y:190, draft:'Reviewed · ready to publish'},
  {n:'Via Normale', c:'Cima Ovest', g:'III', p:9, s:3, mp:1, x:318, y:262},
  {n:'Demuth', c:'Cima Ovest', g:'VI', p:12, s:2, mp:1, x:352, y:264},
  {n:'Spigolo di Frida', c:'Punta di Frida', g:'IV+', p:6, s:2, mp:1, x:604, y:250},
  {n:'Boulder lane', c:'Sasso di Sesto', g:'6b', p:1, s:1, mp:0, x:770, y:300},
  {n:'Sport wall left', c:'Sasso di Sesto', g:'6a', p:1, s:1, mp:0, x:788, y:320},
  {n:'Ghiaione crack', c:'Torre di Toblin', g:'V', p:3, s:1, mp:0, x:745, y:140},
  {n:'Slab warm-up', c:'Sasso di Sesto', g:'5c', p:1, s:1, mp:0, x:760, y:330}
];

const CAPS = [
  {id:'queue', t:'Search queue', d:'28 routes · about 84 searches', st:'need'},
  {id:'recipe', t:'Recipe: local blog A', d:'3 samples · 1 issue', st:'need'},
  {id:'hut', t:'Recipe: hut website', d:'approved · 9 pages captured', st:'done'},
  {id:'video', t:'video channel', d:'3 videos · transcripts queued', st:'running'},
  {id:'gbA', t:'guidebook A photos', d:'24 pages · Michel', st:'done'},
  {id:'db1', t:'database 1', d:'212 records · by API', st:'done'}
];
const SAMPLES = [
  {t:'Spigolo Giallo, agosto 2023', url:'local-blog-a.example/2023/08/spigolo-giallo', imgs:3, got:3, kb:84, first:'Salita del 2023 allo Spigolo Giallo. La via ha uno sviluppo di circa 350 m…'},
  {t:'Comici-Dimai: la nord', url:'local-blog-a.example/2022/07/comici-nord', imgs:5, got:5, kb:112, first:'La parete nord della Cima Grande, via Comici-Dimai, 17 tiri…'},
  {t:'Galleria: Tre Cime 2021', url:'local-blog-a.example/2021/09/galleria', imgs:9, got:2, kb:41, first:'Qualche foto dal giro delle Tre Cime, settembre 2021…'}
];

const RECORDS = [
  {src:'guidebook A', ref:'p112', route:'Gelbe Kante', l:'de', st:'done'},
  {src:'local blog A', ref:'p-0412', route:'Spigolo Giallo', l:'it', st:'done'},
  {src:'database 1', ref:'r-88213', route:'Spigolo Giallo', l:'en', st:'done'},
  {src:'local blog A', ref:'p-0431', route:'Dibona + Giallo in giornata', l:'it', st:'done'},
  {src:'guidebook A', ref:'p118', route:'Dibonakante', l:'de', st:'running'},
  {src:'hut website', ref:'p-03', route:'Via normale', l:'it', st:'queued'}
];

const GROUPS = [
  {s:.94, name:'Spigolo Giallo', recs:[['database 1','Spigolo Giallo','en'],['guidebook A','Gelbe Kante','de'],['local blog A','Spigolo Giallo (Comici)','it']],
    why:['Same peak in all three: Cima Piccola','“Gelbe Kante” translates to “yellow edge”','First ascent 1933 in 2 of 3'], neg:['Lengths differ: 300, 330, 350 m'],
    rows:[['Name',['Spigolo Giallo','Gelbe Kante<i>yellow edge</i>','Spigolo Giallo (Comici)'],0],['Peak',['Cima Piccola','Kleine Zinne<i>Cima Piccola</i>','Cima Piccola'],0],['Length',['330 m','ca. 300 m','circa 350 m'],1],['Pitches',['pitch list 1–13','12 SL','14 tiri'],1],['Grade',['VI+','VI','VI/VI+'],1],['First ascent',['1933','1933','—'],0]]},
  {s:.91, name:'Comici-Dimai', recs:[['database 1','Comici-Dimai','en'],['database 2','Comici-Führe Nordwand','de'],['local blog A','Comici-Dimai','it']],
    why:['North face of Cima Grande in all three','Same first ascent party named'], neg:['Pitches 17 vs 15'],
    rows:[['Name',['Comici-Dimai','Comici-Führe Nordwand<i>Comici route, north face</i>','Comici-Dimai'],0],['Peak',['Cima Grande','Große Zinne','Cima Grande'],0],['Pitches',['17','15 SL','17 tiri'],1]]},
  {s:.88, name:'Cassin-Ratti', recs:[['database 1','Cassin-Ratti','en'],['guidebook A','Cassin-Führe','de']],
    why:['North face of Cima Ovest','Grade and length agree'], neg:[],
    rows:[['Name',['Cassin-Ratti','Cassin-Führe<i>Cassin route</i>'],0],['Peak',['Cima Ovest','Westliche Zinne'],0],['Length',['500 m','500 m'],0]]},
  {s:.86, name:'Via Normale, Cima Grande', recs:[['database 1','Normal Route','en'],['database 2','Normalweg','de'],['hut website','Via normale','it']],
    why:['South side, same start gully'], neg:['Hut page also lists the Cima Piccola normal route'],
    rows:[['Name',['Normal Route','Normalweg<i>normal route</i>','Via normale<i>normal route</i>'],0],['Peak',['Cima Grande','Große Zinne','Cima Grande, Cima Piccola'],1]]},
  {s:.81, name:'Dülfer', recs:[['database 1','Dülfer','en'],['guidebook A','Dülferriss','de']],
    why:['Same peak, same aspect','Names match after removing “-riss”'], neg:[],
    rows:[['Name',['Dülfer','Dülferriss<i>Dülfer crack</i>'],0],['Peak',['Cima Grande','Große Zinne'],0]]},
  {s:.58, name:'Spigolo Dibona ?', manual:true, recs:[['database 1','Spigolo Dibona','en'],['guidebook A','Dibonakante','de'],['local blog A','Dibona + Giallo in giornata','it']],
    why:['Names translate'], neg:['Blog post describes two routes in one day','Lengths 550 m vs 1100 m'],
    rows:[['Name',['Spigolo Dibona','Dibonakante<i>Dibona edge</i>','Dibona + Giallo in giornata<i>Dibona and Giallo in one day</i>'],1],['Peak',['Cima Grande','Große Zinne','Cima Grande, Cima Piccola'],1],['Length',['550 m','ca. 550 m','1100 m in totale'],1],['Pitches',['16','16 SL','30 tiri'],1]]}
];
const MAP_OPTS = ['Spigolo Dibona','Spigolo Giallo','New route','Link-up page, not one route'];

const DRAFTS = [
  {n:'Spigolo Giallo', c:'Cima Piccola', st:'in review'},
  {n:'Cassin-Ratti', c:'Cima Ovest', st:'reviewed'},
  {n:'Comici-Dimai', c:'Cima Grande', st:'waits for match'},
  {n:'Dülfer', c:'Cima Grande', st:'in review'},
  {n:'Via Normale', c:'Cima Grande', st:'in review'},
  {n:'Innerkofler', c:'Cima Piccola', st:'drafted'}
];

const SRC = {
  A:{n:'guidebook A', l:'de', kind:'photo of page 112', rights:'own copy', cap:'capture/guidebook-a/p112.jpg'},
  B:{n:'local blog A', l:'it', kind:'web page', rights:'copyrighted', cap:'capture/local-blog-a/p-0412.html'},
  C:{n:'database 1', l:'en', kind:'database record', rights:'copyrighted', cap:'capture/database-1/r-88213.json'},
  S:{n:'descent sketch', l:'en', kind:'drawing, uploaded by Dan', rights:'own', cap:'capture/uploads/dan-descent-sketch.jpg'}
};
/* [source, value, original words, machine translation, counted?] */
const FIELDS = [
  {k:'length', name:'Length', opts:[['A','300 m','Wandhöhe ca. 300 m','wall height approx. 300 m'],['B','350 m','sviluppo di circa 350 m','about 350 m of climbing'],['C','330 m','330m','']]},
  {k:'grade', name:'Grade', opts:[['A','VI','VI',''],['B','VI / VI+','VI/VI+ (un passo)','VI/VI+ (one move)'],['C','VI+','VI+','']], note:'UIAA, native grade kept. British technical ≈ 5b, shown as approximate.'},
  {k:'pitches', name:'Pitch count', opts:[['A','12','12 SL','12 pitches'],['B','14','14 tiri','14 pitches'],['C','13','pitch list P1 to P13, no total given','',true]]},
  {k:'agreed'}, {k:'pitch'}, {k:'approach'}
];
const LEDGER0 = [
  {k:'method', f:'Method', v:'q', quotes:[{t:'über den Normalweg abseilen', lang:'de', ref:'guidebook A · p.112', tr:'abseil down the normal route'},{t:'poi a piedi lungo il canalone fino al sentiero 101', lang:'it', ref:'local blog A · p-0412', tr:'then on foot down the gully to path 101'}], prov:[{t:'src', l:'guidebook A · p.112'},{t:'src', l:'local blog A · p-0412'}], by:'Michel · 1 Dec'},
  {k:'abseils', f:'Abseils, number and length', v:null},
  {k:'anchor1', f:'First anchor', v:'q', quotes:[{t:'erste Abseilstelle am Gipfelgrat, Ringhaken links', lang:'de', ref:'guidebook A · p.112', tr:'first abseil point on the summit ridge, ring peg on the left'}], prov:[{t:'src', l:'guidebook A · p.112'}], by:'Michel · 1 Dec'},
  {k:'rope', f:'Rope needed', v:'2 × 50 m', prov:[{t:'cur', l:'entered by Dan · 28 Nov', note:'Dan: from a 2019 ascent and the upload “descent sketch”.'}]},
  {k:'line', f:'Descent line', v:'Drawn on the map from the summit to path 101', prov:[{t:'cur', l:'placed by curator · Michel · 1 Dec'}]},
  {k:'anchors', f:'Anchors 2 to 6, positions', v:null},
  {k:'bad', f:'Bad-weather option', v:null}
];
/* every descent clause any captured source states, in page order; none is ranked or preselected */
const DQ = [
  {s:'A', ref:'guidebook A · p.112', lead:'Abstieg: ', t:'über den Normalweg abseilen', tr:'abseil down the normal route', tail:'; '},
  {s:'A', ref:'guidebook A · p.112', lead:'', t:'erste Abseilstelle am Gipfelgrat, Ringhaken links', tr:'first abseil point on the summit ridge, ring peg on the left', tail:'.'},
  {s:'B', ref:'local blog A · p-0412', lead:'Discesa: ', t:'dalla cima si scende per la via normale', tr:'from the summit go down the normal route', tail:' '},
  {s:'B', ref:'local blog A · p-0412', lead:'', t:'con sei calate da 25 m', tr:'with six abseils of 25 m', tail:', '},
  {s:'B', ref:'local blog A · p-0412', lead:'', t:'poi a piedi lungo il canalone fino al sentiero 101', tr:'then on foot down the gully to path 101', tail:'.'}
];
const DPIC = [
  {d:'summit ridge, first anchor mark', x:140, y:40, w:70, h:46},
  {d:'abseil line with five ring marks', x:186, y:86, w:96, h:150},
  {d:'gully and path 101 at the bottom', x:236, y:236, w:150, h:60}
];

const TRAILS = {
  sg:[
    {f:'Abseils', chain:[
      ['Curated record','cur','@abseils','record/italy/dolomites/cima-piccola/spigolo-giallo.json · v3'],
      ['Review decision','cur','@abseils-by','review-1 · descent section, human only'],
      ['Native record','src','“sei calate da 25 m”, kept in Italian','extract/local-blog-a/p-0412.json · extract-3'],
      ['Capture','src','Raw page as fetched, 84 KB, 3 pictures','capture/local-blog-a/p-0412.html · capture-2 · recipe local-blog-a v1'],
      ['Lead','','local blog A, approved by Dan, 23 Nov','leads.json #005 · survey-1']]},
    {f:'Length', chain:[
      ['Curated record','cur','@length','record/…/spigolo-giallo.json · v3'],
      ['Review decision','cur','@length-by','review-1'],
      ['Native records','src','“Wandhöhe ca. 300 m” · “sviluppo di circa 350 m”','extract/guidebook-a/p112.json · extract/local-blog-a/p-0412.json'],
      ['Captures','src','Photo of page 112 · raw web page','capture/guidebook-a/p112.jpg · capture/local-blog-a/p-0412.html'],
      ['Leads','','guidebook A (own copy) · local blog A','leads.json #015, #005 · survey-1']]},
    {f:'Rope needed', chain:[
      ['Curated record','cur','<b>2 × 50 m</b>','record/…/spigolo-giallo.json · v3'],
      ['Curator entry','cur','Entered by Dan, 28 Nov, from a 2019 ascent','review-1 · no source page'],
      ['Upload','','descent sketch, Dan, own','capture/uploads/dan-descent-sketch.jpg']]}
  ],
  cr:[
    {f:'Grade', chain:[
      ['Curated record','cur','<b>VIII-</b> per database 1 and guidebook A','record/italy/dolomites/cima-ovest/cassin-ratti.json · v1'],
      ['Review decision','cur','Accepted by Dan, 30 Nov','review-3'],
      ['Native records','src','“VIII-” · “VIII-”','extract/database-1/r-88240.json · extract/guidebook-a/p121.json'],
      ['Leads','','database 1 · guidebook A (own copy)','leads.json #001, #015 · survey-1']]},
    {f:'Descent', chain:[
      ['Curated record','cur','<b>Walk off by the normal route</b>','record/…/cassin-ratti.json · v1'],
      ['Review decision','cur','Quoted by Dan in the descent ledger, 30 Nov','review-3 · human only'],
      ['Native record','src','“Abstieg über den Normalweg”','extract/guidebook-a/p121.json']]}
  ]
};

/* ============================== STATE ============================== */
const S = {
  screen:'home', theme:'system',
  dock:'top', detail:false, wideRight:true, legendOpen:false, keysOpen:false,
  back:null, reviewSeen:false,
  focus:{inbox:0, lead:4, route:0, match:0, field:0, extract:1, norm:0},
  cap:'recipe', pub:'cr', trail:0,
  leadFilter:'all', booksOverview:false, leadState:{}, added:[],
  rtick:{}, rfilter:{mp:true, grade:false, two:false},
  groupState:{}, mapping:{}, sample:0, recipeOk:false, queueOn:false,
  radius:2, place:'Tre Cime di Lavaredo', langs:{it:true,de:true,en:true,fr:false}, foundSel:0,
  field:{}, own:{}, ownOpen:null, trOpen:{}, evTab:null, evTr:false, evCollapsed:null, agreedOpen:false, pitchSel:6,
  ledger:LEDGER0.map(r=>({...r})), dFocus:'abseils', zone:'fields', ledTr:{}, justRecorded:null,
  pick:null, draftVal:'', draftNote:'',
  reviewDone:false, published:{}, pubCheck:{}, normTr:false, done:{}, undo:[], sessionRec:{}, focusNext:null
};
const PREF_KEY = 'research-desk-d-final';
function loadPrefs(){ try{ const p = JSON.parse(localStorage.getItem(PREF_KEY)||'{}'); if(p.dock==='right'||p.dock==='top') S.dock=p.dock; if(typeof p.detail==='boolean') S.detail=p.detail; if(typeof p.wideRight==='boolean') S.wideRight=p.wideRight; }catch(e){} }
function savePrefs(){ try{ localStorage.setItem(PREF_KEY, JSON.stringify({dock:S.dock, detail:S.detail, wideRight:S.wideRight})); }catch(e){} }

/* ============================ PIPELINE ============================ */
const STW = {done:'done', need:'needs you', running:'running', waiting:'waiting'};
function leadSt(i){ return S.leadState[i] || FLAT[i].st; }
function openFields(){ return [0,1,2].filter(i => fieldDecided(i)===null).length; }
/* For a stage that needs a person, the count IS the open count and the words say what is open:
   "10 to decide". Other stages show their total and a state word. */
function stagesData(){
  const openLeads = FLAT.filter((l,i)=>leadSt(i)==='found').length;
  const waitG = GROUPS.filter((g,i)=>!S.groupState[i]).length;
  const capNeeds = (S.recipeOk?0:1) + (S.queueOn?0:1);
  const pubReady = readyRoutes();
  const rev = draftsToReview();
  return [
    {id:'brief', n:'Brief', st:'done', ct:`${S.radius} km`, sub:'done', full:`done · ${S.radius} km radius, 3 languages`, p:100},
    openLeads ? {id:'survey', n:'Survey', st:'need', ct:String(openLeads), sub:'to decide', full:`needs you · ${openLeads} of ${FLAT.length} leads to decide`, p:Math.round(100*(FLAT.length-openLeads)/FLAT.length)}
              : {id:'survey', n:'Survey', st:'done', ct:String(FLAT.length), sub:'done', full:`done · all ${FLAT.length} leads decided`, p:100},
    {id:'roster', n:'Roster', st:'done', ct:'212', sub:'done', full:'done · 212 routes on 19 crags, 24 pass the filter', p:100},
    capNeeds ? {id:'capture', n:'Capture', st:'need', ct:String(capNeeds), sub:'to check', full:`needs you · ${[S.recipeOk?'':'1 recipe', S.queueOn?'':'1 search queue'].filter(Boolean).join(' and ')} to check · 61 of 180 pages captured`, p:34}
             : {id:'capture', n:'Capture', st:'running', ct:'61/180', sub:'running', full:'running · 61 of 180 pages captured', p:34},
    {id:'extract', n:'Extract', st:'running', ct:'23/61', sub:'running', full:'running · 23 of 61 pages extracted (extract-3)', p:38},
    waitG ? {id:'match', n:'Match', st:'need', ct:String(waitG), sub:'to confirm', full:`needs you · ${waitG} of ${GROUPS.length} groups to confirm`, p:Math.round(100*(GROUPS.length-waitG)/GROUPS.length)}
          : {id:'match', n:'Match', st:'done', ct:String(GROUPS.length), sub:'done', full:`done · all ${GROUPS.length} groups decided`, p:100},
    {id:'normalise', n:'Normalise', st:'done', ct:'28', sub:'done', full:'done · 28 drafts', p:100},
    {id:'review', n:'Review', st:'need', ct:String(rev), sub:'to review', full:`needs you · ${rev} of 28 drafts to review`, p:11},
    pubReady ? {id:'publish', n:'Publish', st:'need', ct:String(pubReady), sub:'to publish', full:`needs you · ${pubReady} route${pubReady>1?'s':''} ready to publish (no open disagreements)`, p:4}
             : {id:'publish', n:'Publish', st:'waiting', ct:'0', sub:'none ready', full:'waiting · no route is ready (a route with open disagreements never counts)', p:4}
  ];
}
function glyph(st){
  const w = 'width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"';
  if(st==='done') return `<svg ${w}><circle cx="8" cy="8" r="6.5" fill="var(--text-2)"/><path d="M5 8.2 L7.2 10.2 L11 6.2" stroke="var(--panel)" stroke-width="1.7" fill="none" stroke-linecap="round"/></svg>`;
  if(st==='running') return `<svg ${w}><circle class="spin" style="transform-box:fill-box" cx="8" cy="8" r="6" fill="none" stroke="var(--cur-line)" stroke-width="2" stroke-dasharray="4 3"/><circle cx="8" cy="8" r="2.2" fill="var(--cur-line)"/></svg>`;
  if(st==='need') return `<svg ${w}><rect x="3.3" y="3.3" width="9.4" height="9.4" transform="rotate(45 8 8)" fill="var(--conf)"/></svg>`;
  return `<svg ${w}><circle cx="8" cy="8" r="5.5" fill="var(--panel)" stroke="var(--muted)" stroke-width="1.6"/></svg>`;
}
const STAGE_OF = {home:null, brief:'brief', survey:'survey', roster:'roster', capture:'capture', extract:'extract', match:'match', normalise:'normalise', review:'review', publish:'publish'};
/* The pipeline never moves on its own: its mode depends only on the person's choices. */
/* Stage detail (all state words) and the right bar's width are separate settings; docking changes neither. */
function plMode(){ return S.dock==='right' ? (S.wideRight ? 'right' : 'narrow') : (S.detail ? 'top' : 'line'); }
function detailOn(){ return S.detail; }
function readyRoutes(){ return (S.published.cr?0:1) + (S.reviewDone && openFields()===0 && !S.published.sg ? 1 : 0); }
function draftsToReview(){ return S.reviewDone && openFields()===0 ? 2 : 3; }
/* the one unit everywhere: decisions waiting for a person */
function decisionsFor(id){
  switch(id){
    case 'survey': return FLAT.filter((l,i)=>leadSt(i)==='found').length;
    case 'recipe': return S.recipeOk?0:1;
    case 'queue': return S.queueOn?0:1;
    case 'match': return GROUPS.filter((g,i)=>!S.groupState[i]).length;
    case 'review': return draftsToReview();
    case 'publish': return readyRoutes();
  } return 0;
}
function totalDecisions(){ return INBOX.reduce((n,i)=>n+decisionsFor(i.id),0); }
function openInbox(){ return INBOX.filter(i=>decisionsFor(i.id)>0); }
const LEGEND_HTML = `<span>${glyph('need')} needs you <i>(diamond, with what is open)</i></span><span>${glyph('running')} running</span><span>${glyph('done')} done</span><span>${glyph('waiting')} waiting</span>`;
function pipelineHTML(mode){
  const st = stagesData(), cur = STAGE_OF[S.screen];
  const nOpen = totalDecisions();
  return `<button class="pl-home ${S.screen==='home'?'cur':''}" ${A('home')} ${T('nav-home')} title="Inbox: ${nOpen} decisions waiting for you, the sum of the stage counts (i)" aria-label="Inbox, ${nOpen} decisions waiting for you">
      <svg class="ico" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M2 10 L4.5 3.5 H13.5 L16 10 V15 H2 Z"/><path d="M2 10 H6 L7 12 H11 L12 10 H16"/></svg><span class="nm">Inbox</span><span class="ct">${nOpen}</span></button>
    <ol class="pl-stages" aria-label="Research pipeline">${st.map((s,i)=>`<li><button class="pl-st ${s.st} ${cur===s.id?'cur':''}" ${A('stage',s.id)} ${T('stage-'+s.id)} data-stage="${s.id}" data-state="${s.st}"
        data-tip="${i+1} ${s.n}: ${esc(s.full)}" title="${i+1} ${s.n}: ${esc(s.full)}" aria-label="Stage ${i+1}, ${s.n}: ${esc(s.full)}" ${cur===s.id?'aria-current="step"':''}>
        <span class="no">${i+1}</span><span class="nm" data-role="name">${s.n}</span>
        <span class="g" data-role="glyph">${glyph(s.st)}</span><span class="ct" data-role="count">${s.ct}</span><span class="sub" data-role="state">${s.sub}</span>
      </button></li>`).join('')}</ol>
    ${mode==='right'?`<div class="pl-legend" ${T('pipeline-legend-inline')}>${LEGEND_HTML}</div>`:''}`;
}
/* One-line strip: if it does not fit, drop words in this order, never a name:
   1 state words of stages that do not need a person, 2 tighter spacing, 3 the word "Inbox" (icon, count and label stay),
   4 need words (count, shape and accessible label stay). Runs on every render, so it re-fits when counts change. */
function fitPipeline(){
  const ol = pl.querySelector('.pl-stages'); if(!ol) return;
  pl.classList.remove('fit1','fit2','fit3','fit4');
  if(!(S.dock==='top')) { document.body.dataset.fit='0'; return; }
  /* a stage overflows when its content is wider than its own box (padding eaten) or a name is cut */
  const over = () => ol.scrollWidth > ol.clientWidth + 1 || Array.from(ol.querySelectorAll('.pl-st')).some(b => b.scrollWidth > b.clientWidth + 1) || Array.from(ol.querySelectorAll('.nm')).some(n => n.scrollWidth > n.clientWidth + 1);
  let lvl = 0;
  while(over() && lvl < 4){ lvl++; pl.classList.add('fit'+lvl); }
  document.body.dataset.fit = String(lvl);
}

/* =============================== MAP =============================== */
const PEAKS = {
  ovest:'290,215 305,195 330,188 352,196 372,212 370,238 355,258 330,266 305,258 292,240',
  grande:'405,205 420,180 448,170 478,176 498,196 500,225 488,250 460,262 430,258 410,240',
  piccola:'528,230 538,212 556,205 575,212 585,230 580,252 562,262 542,258 530,246',
  frida:'590,240 600,234 610,242 607,256 595,258',
  picc2:'578,270 586,264 594,270 590,280 580,281'
};
function northEdge(pts){ const a=pts.split(' '); return a.slice(0,Math.ceil(a.length/2)+1).join(' '); }
let mapN = 0;
function mapSVG(o={}){
  const id = 'm'+(mapN++);
  let vb = o.vb || '110 70 740 440';
  if(o.radius){ const W=Math.max(900,o.radius*200*2*1.2), H=W*580/900; vb=`${455-W/2} ${260-H/2} ${W} ${H}`; }
  let s = `<svg class="map" viewBox="${vb}" role="img" aria-label="Sketch map of the Tre Cime di Lavaredo area (sample)">
  <defs>
    <pattern id="${id}s" width="9" height="9" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="var(--m-scree)"/><circle cx="6.5" cy="6" r=".8" fill="var(--m-scree)"/></pattern>
    <pattern id="${id}r" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><line x1="0" y1="0" x2="0" y2="5" stroke="var(--m-rock-edge)" stroke-width=".6" opacity=".45"/></pattern>
  </defs>
  <rect x="-3000" y="-3000" width="7000" height="7000" fill="var(--m-ground)"/>
  <g fill="none" stroke="var(--m-contour)" stroke-width="1.2">
    <path d="M80,260 C60,30 340,0 470,8 C660,15 840,80 845,255 C850,430 640,480 450,478 C260,476 95,450 80,260Z"/>
    <path d="M140,250 C130,80 350,50 465,55 C620,58 770,110 775,250 C780,380 610,420 450,418 C290,416 150,400 140,250Z"/>
    <path d="M200,245 C195,120 360,95 460,98 C590,100 710,140 712,245 C714,340 590,370 455,368 C320,366 205,350 200,245Z" stroke-width="1.6"/>
    <path d="M250,240 C250,150 380,130 460,135 C560,138 660,160 660,240 C660,310 560,330 450,328 C340,326 250,320 250,240Z"/>
    <path d="M30,560 C200,520 360,540 470,530 C640,515 780,540 890,500"/>
  </g>
  <path d="M275,268 C350,298 520,300 625,282 L648,336 C520,356 360,352 262,322Z" fill="url(#${id}s)"/>
  <path d="M290,170 C360,140 520,140 600,190 L580,205 C520,170 380,165 300,190Z" fill="url(#${id}s)" opacity=".7"/>
  <g fill="var(--m-water)"><ellipse cx="770" cy="150" rx="14" ry="8"/><ellipse cx="795" cy="160" rx="9" ry="6"/></g>
  <path d="M20,580 C90,540 140,500 200,468" fill="none" stroke="var(--m-road)" stroke-width="5"/>
  <g fill="none" stroke="var(--m-path)" stroke-width="1.6" stroke-dasharray="5 4">
    <path d="M250,440 C320,430 400,420 470,412 C530,406 570,404 600,400"/>
    <path d="M600,400 C630,370 660,330 680,300"/>
    <path d="M250,440 C220,380 215,300 235,262 C260,190 330,135 420,122 C520,110 640,105 720,110"/>
    <path d="M680,300 C700,230 712,170 720,110"/>
  </g>
  <g font-family="var(--f-mono)" font-size="9" fill="var(--m-path)"><text x="398" y="432">101</text><text x="645" y="352">101</text><text x="300" y="158">105</text><text x="712" y="200">102</text></g>`;
  for(const k in PEAKS){
    s += `<polygon points="${PEAKS[k]}" fill="var(--m-rock)"/><polygon points="${PEAKS[k]}" fill="url(#${id}r)"/>
    <polyline points="${northEdge(PEAKS[k])}" fill="none" stroke="var(--m-rock-edge)" stroke-width="3" stroke-linejoin="round"/>`;
  }
  s += `<text class="pk" x="331" y="176" text-anchor="middle">CIMA OVEST</text><text class="el" x="331" y="230" text-anchor="middle">2973</text>
  <text class="pk" x="452" y="158" text-anchor="middle">CIMA GRANDE</text><text class="el" x="452" y="220" text-anchor="middle">2999</text>
  <text class="pk" x="557" y="196" text-anchor="middle">CIMA PICCOLA</text><text class="el" x="556" y="238" text-anchor="middle">2857</text>
  <text class="pl" x="616" y="240" font-size="9" opacity=".8">P. di Frida</text>
  <g fill="var(--panel)" stroke="var(--m-label)" stroke-width="1.4"><rect x="244" y="434" width="12" height="12"/><rect x="594" y="394" width="12" height="12"/><rect x="714" y="104" width="12" height="12"/></g>
  <rect x="166" y="456" width="38" height="22" rx="2" fill="var(--panel)" stroke="var(--m-label)" stroke-width="1.4"/>
  <text x="185" y="471" text-anchor="middle" font-weight="700" font-size="12" fill="var(--m-label)">P</text>
  <text class="pl" x="262" y="452">Rif. Auronzo <tspan class="el">2320</tspan></text>
  <text class="pl" x="612" y="414">Rif. Lavaredo <tspan class="el">2344</tspan></text>
  <text class="pl" x="732" y="114">Rif. Locatelli <tspan class="el">2405</tspan></text>
  <text class="pl" x="128" y="496">car park</text>
  <path d="M672,296 q8,4 16,0 M672,304 q8,-4 16,0" fill="none" stroke="var(--m-label)" stroke-width="1.4"/>
  <text class="pl" x="694" y="304">Forcella Lavaredo <tspan class="el">2454</tspan></text>
  <g transform="translate(852,40)" fill="var(--m-label)"><path d="M0,-18 L6,4 L0,0 L-6,4Z"/><text y="18" text-anchor="middle" font-size="10" font-weight="700">N</text></g>
  <g transform="translate(130,90)" stroke="var(--m-label)" fill="var(--m-label)"><line x1="0" y1="0" x2="100" y2="0" stroke-width="2"/><line x1="0" y1="-4" x2="0" y2="4"/><line x1="100" y1="-4" x2="100" y2="4"/><text x="50" y="16" text-anchor="middle" font-size="9.5" stroke="none" font-family="var(--f-mono)">500 m</text></g>`;
  if(o.radius){
    const r = o.radius*200;
    s += `<circle cx="455" cy="260" r="${r}" fill="var(--cur-bg)" fill-opacity=".5" stroke="var(--cur-line)" stroke-width="2" stroke-dasharray="8 6" vector-effect="non-scaling-stroke"/>
    <line x1="455" y1="260" x2="${455+r}" y2="260" stroke="var(--cur-line)" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
    <text x="${455+r/2}" y="${260+r*0.1}" text-anchor="middle" font-family="var(--f-mono)" font-weight="600" font-size="${r*0.07}" fill="var(--cur)">${o.radius} km</text>
    <circle cx="455" cy="260" r="${r*0.02+4}" fill="var(--text)" stroke="var(--panel)" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
  }
  (o.lines||[]).forEach(l => {
    const src = l.p==='src';
    s += `<path d="${l.d}" fill="none" stroke="${src?'var(--src-line)':'var(--cur-line)'}" stroke-width="${l.on?4.5:3}" ${src?'':'stroke-dasharray="7 4"'} stroke-linecap="round" ${l.on?'':'opacity=".75"'}/>`;
    if(l.label) s += `<text class="ft" x="${l.lx}" y="${l.ly}" fill="${src?'var(--src)':'var(--cur)'}">${l.label}</text>`;
  });
  (o.pins||[]).forEach(p => {
    const src = p.p==='src', c = src?'var(--src-line)':'var(--cur-line)';
    const mk = p.p==='none' ? `<circle r="7" fill="none" stroke="var(--muted)" stroke-width="1.5" stroke-dasharray="2 2"/>`
      : p.p==='route' ? `<circle r="6.5" fill="${p.off?'var(--m-ground)':'var(--text)'}" stroke="${p.off?'var(--muted)':'var(--m-ground)'}" stroke-width="2"/>`
      : src ? `<rect x="-6" y="-6" width="12" height="12" transform="rotate(45)" fill="${c}" stroke="var(--m-ground)" stroke-width="2"/>`
            : `<circle r="7" fill="var(--m-ground)" stroke="${c}" stroke-width="3"/>`;
    const act = p.a ? `data-a="${p.a}" data-v="${p.v}" ${p.test?T(p.test):''} role="button" aria-label="${esc(p.aria||p.label||'')}"` : '';
    s += `<g class="pin ${p.on?'sel':''}" transform="translate(${p.x},${p.y})" ${p.link?`data-link="${p.link}"`:''} ${act}>
      <circle class="ring" r="15"/>${p.on?`<circle r="15" fill="none" stroke="var(--text)" stroke-width="2"/>`:''}${mk}
      ${p.n?`<text y="3.5" text-anchor="middle" font-size="9" font-weight="700" fill="${src?'#1a1a1a':'var(--cur)'}">${p.n}</text>`:''}
      ${p.label&&p.tx!==undefined?`<line x1="0" y1="0" x2="${p.tx-p.x}" y2="${p.ty-p.y}" stroke="var(--muted)" stroke-width=".8"/>`:''}
      ${p.label?`<text class="ft" x="${p.tx!==undefined?p.tx-p.x+(p.anchor==='end'?-4:4):(p.lx??12)}" y="${p.tx!==undefined?p.ty-p.y+3:(p.ly??4)}" fill="${p.p==='none'||p.p==='route'?'var(--m-label)':src?'var(--src)':'var(--cur)'}" text-anchor="${p.anchor||'start'}">${p.label}</text>`:''}
      ${p.a?`<circle class="hit" r="${p.hit||26}"/>`:''}</g>`;
  });
  return s + '</svg>';
}
const LEGEND = `<div class="legend"><span class="sw"><span class="src-tag">from source</span> solid, diamond</span><span class="sw"><span class="cur-tag">placed by curator</span> dashed, ring</span></div>`;

/* ============================ HELPERS ============================ */
function panel(kind, head, body, foot, extra){
  return `<section class="pn ${kind}" ${extra||''}>${head?`<div class="pn-h">${head}</div>`:''}${body!==null?`<div class="pn-b">${body}</div>`:''}${foot?`<div class="pn-f">${foot}</div>`:''}</section>`;
}
/* status line in the footer: it never covers an action */
function toast(m){ const t=$('#status'); t.textContent=m; t.classList.remove('fresh'); void t.offsetWidth; t.classList.add('fresh'); t.title=m; fitKeys(); clearTimeout(t._h); t._h=setTimeout(()=>{ t.textContent=''; fitKeys(); },8000); }

/* ============================== SCREENS ============================== */
const SCR = {};

/* ---------- home: the inbox ---------- */
SCR.home = () => {
  const f = S.focus.inbox, max = Math.max(...INBOX.map(i=>i.u)), nOpen = totalDecisions(), nItems = openInbox().length;
  const wide = !(S.dock==='right' && innerWidth < 1360);
  const p1 = panel('list',
    `<div class="row"><span class="eyebrow">Researches</span><span class="spacer"></span><button class="newbtn" ${A('go','brief')} ${T('new-research')}>New research</button></div>`,
    `<ul class="q">${RESEARCHES.map((r,i)=>`<li><button class="qi ${i===0?'on':''}" ${A('research',r.id)} ${T('research-'+r.id)}><span class="stage">${r.area}</span><span class="t">${r.n}</span><span class="m"><span>${i===0?nOpen+' decisions waiting':r.m}</span><span class="mono">${r.code}</span></span></button></li>`).join('')}</ul>`,
    `<span class="muted small">Runs so far: survey-1, roster-1, capture-2, extract-3, match-1, normalise-2</span>`);
  const p2 = panel('dec', null,
    `<div class="ib-h"><div><div class="eyebrow">Tre Cime di Lavaredo · inbox</div><h1 ${T('inbox-headline')}>${nOpen} decisions waiting</h1>
      <div class="sum">In ${nItems} inbox items. Each count is a decision only a person can make (a lead, a recipe, a match group, a draft, a route); the Inbox badge and the stage counts use the same unit. The top item frees the most work.</div></div>
      <div class="ib-sort">Sorted by <b>work unblocked</b></div></div>
    <ul class="ibl">${INBOX.map((i,n)=>{ const c = decisionsFor(i.id); const t = {survey:`Approve ${c} leads`, match:`Confirm ${c} match groups`, review:`Review ${c} drafts, starting with Spigolo Giallo`, publish:`Publish ${c} ready route${c===1?'':'s'}`}[i.id] || i.t;
      return `<li><button class="ibr ${n===f?'on':''} ${c?'':'done'}" ${A('inbox',i.id)} ${T('inbox-item-'+i.id)}>
      <span class="stage">${i.stage}<br><span class="ibc" ${T('inbox-count-'+i.id)}>${c} to decide</span></span>
      <span><span class="t" style="display:block">${c?t:i.t+' · done'}</span><span class="d" style="display:block">${i.d}</span></span>
      <span class="unb"><span class="n">${i.u}<small>${i.unit}</small></span><span class="bar"><i style="width:${Math.max(4,i.u/max*100)}%"></i></span></span>
      <span class="who">${i.who}<br><span class="mono">${i.run}</span></span></button></li>`}).join('')}</ul>
    <div class="ib-group">Running, nothing to decide</div>
    <ul class="ibl">
      <li class="ibr"><span class="stage">Extract</span><span><span class="t" style="display:block;font-weight:500">Extracting 23 of 61 pages</span><span class="d" style="display:block">extract-3 · picture agent labelling 140 images</span></span><span class="unb"><span class="bar"><i style="width:38%"></i></span></span><span class="who">agent</span></li>
      <li class="ibr"><span class="stage">Capture</span><span><span class="t" style="display:block;font-weight:500">Search queue paused for today</span><span class="d" style="display:block">resumes Thu 3 Dec, 40 searches a day</span></span><span class="unb"><span class="bar"><i style="width:12%"></i></span></span><span class="who">queue</span></li>
    </ul>`);
  const p3 = panel('mapp', `<div class="eyebrow">Where the decisions are</div>`,
    `<div class="map-wrap">${mapSVG({pins:[
      {x:566,y:286,p:'cur',label:'Spigolo Giallo · review',tx:610,ty:350,on:f===4,a:'inbox',v:'review',test:'home-pin-review'},
      {x:452,y:172,p:'cur',label:'Comici-Dimai · match',tx:560,ty:120,on:f===3,a:'inbox',v:'match',test:'home-pin-match'},
      {x:330,y:192,p:'cur',label:'Cassin-Ratti · publish',tx:200,ty:140,on:f===5,a:'inbox',v:'publish',test:'home-pin-publish'}
    ]})}</div><p class="note" style="padding:0 18px">Pins show routes with a decision waiting. Survey and capture items cover the whole area.</p>`);
  /* docked right on a narrow screen: drop the map column so the inbox rows keep their width */
  return wide ? {cols:'228px minmax(0,1fr) minmax(300px,380px)', html:p1+p2+p3} : {cols:'210px minmax(0,1fr)', html:p1+p2};
};

/* ---------- brief ---------- */
SCR.brief = () => {
  const p1 = panel('mapp', `<div class="eyebrow">Point and radius</div>`,
    `<div class="map-wrap" id="briefmap">${mapSVG({radius:S.radius})}
      <div class="legend"><span>Centre 46.6187 N, 12.3036 E</span><span id="boxnote">Box for scrapers: ${(S.radius*2).toFixed(0)} × ${(S.radius*2).toFixed(0)} km, results trimmed to the circle</span></div></div>`);
  const found = [['Tre Cime di Lavaredo','Belluno / South Tyrol, Italy','peak group'],['Rifugio Auronzo','Belluno, Italy','hut']];
  const p2 = panel('dec', `<div class="eyebrow">Brief · new research</div><h1>Where are we looking?</h1>`,
    `<div class="form">
      <label for="place">Place</label>
      <input id="place" class="field-in" value="${esc(S.place)}" autocomplete="off" data-in="place" ${T('brief-place')}>
      <div class="found" id="found">${found.map((x,i)=>`<button class="${i===S.foundSel?'on':''}" ${A('found',i)} ${T('brief-found-'+(i+1))}><span>${x[0]} <span class="muted">· ${x[1]}</span></span><span class="mono muted">${x[2]}</span></button>`).join('')}</div>
      <label for="rad">Radius</label>
      <div class="row"><span class="rv" id="rv">${S.radius} km</span><span class="spacer"></span><span class="muted small">Drive time comes later</span></div>
      <input id="rad" class="range" type="range" min="1" max="6" step="0.5" value="${S.radius}" data-in="radius" ${T('brief-radius')}>
      <label style="margin-top:14px">Languages to search</label>
      <div class="langs">${Object.entries({it:'Italian',de:'German',en:'English',fr:'French'}).map(([k,v])=>`<button class="lang-b" ${A('lang',k)} aria-pressed="${S.langs[k]}" ${T('brief-lang-'+k)}>${v}</button>`).join('')}</div>
      <label style="margin-top:16px">Default databases, always included</label>
      <ul class="dbl"><li><span>database 1</span><span class="chip allowed">allowed</span></li><li><span>database 2</span><span class="chip allowed">allowed</span></li><li><span>database 3</span><span class="chip ask">ask first</span></li><li><span>OpenStreetMap extract</span><span class="chip allowed">allowed</span></li></ul>
      <label style="margin-top:16px">Research id</label>
      <div class="idbox mono">${RID}</div>
    </div>`,
    `<button class="btn primary" ${A('start')} ${T('brief-start')}>Start research ${K('↵')}</button><span class="muted small">Runs the survey agent next</span>`);
  return {cols:'minmax(0,1.25fr) minmax(360px,440px)', html:p1+p2};
};

/* ---------- survey ---------- */
function leadVisible(L,i){
  const f = S.leadFilter;
  if(f==='open') return leadSt(i)==='found';
  if(f==='books') return L.g==='Books to buy';
  if(f==='perm') return L.pm!=='allowed';
  return true;
}
function leadDetail(){
  const i = S.focus.lead, L = FLAT[i], st = leadSt(i);
  const permEv = L.pm==='blocked'
    ? `<div class="r"><div>robots.txt</div><div><span class="mono">Disallow: /threads/</span><div style="margin-top:4px"><span class="src-tag">fetched 23 Nov · survey-1</span></div></div></div>`
    : L.pm==='ask'
    ? `<div class="r"><div>Terms</div><div>Section 6 asks for written consent before automated copying.<div style="margin-top:4px"><span class="src-tag">terms page · survey-1</span></div></div></div><div class="r"><div>Contact</div><div>${L.note||'Not yet asked. Park it and record the contact.'}</div></div>`
    : `<div class="r"><div>robots.txt</div><div><span class="mono">User-agent: * · Allow: /</span><div style="margin-top:4px"><span class="src-tag">fetched 23 Nov · survey-1</span></div></div></div><div class="r"><div>Terms</div><div>No clause on automated access found.</div></div>`;
  const book = L.book ? `<h2 style="margin:4px 0 8px">What the book would add</h2><div class="facts"><div class="r"><div>Where to buy</div><div><button class="linkbtn" ${A('shop','bookshop.example/'+L.n.replace(/ /g,'-'))} ${T('book-shop')}>bookshop.example/${L.n.replace(/ /g,'-')} ↗</button></div></div>
      <div class="r"><div>Edition</div><div>${L.book.ed} · ${L.book.note}</div></div>
      <div class="r"><div>Price</div><div>about ${L.book.price}</div></div>
      <div class="r"><div>Covers</div><div>${L.book.covers} roster routes</div></div>
      <div class="r"><div>States descents</div><div>${L.book.desc} routes · the strict section needs a stated source</div></div>
      <div class="r"><div>Only source for</div><div>${L.book.only} routes</div></div>
</div>
      <p class="muted small" style="margin-top:8px">Coverage is estimated from the publisher’s index pages (sample). Approving puts it on the buy list; nothing is captured until someone photographs pages they own.</p>` : '';
  const undecided = FLAT.map((l,j)=>j).filter(j=>leadSt(j)==='found');
  const why = undecided[0]===i ? ` · first of ${undecided.length} undecided` : st==='found' ? ` · ${undecided.indexOf(i)+1} of ${undecided.length} undecided` : '';
  const head = `<div class="eyebrow" ${T('lead-position')}>Lead ${i+1} of ${FLAT.length}${why} · ${L.g}</div><h1 class="sm">${esc(L.n)}</h1>
    <div class="lineage mono"><span>${RID}</span><span>survey-1</span><span>lead ${String(i+1).padStart(3,'0')}</span></div>
    <div class="row wrap" style="margin-top:8px"><button class="btn small primary" ${A('leadAct','approved')} ${T('lead-approve')}>${L.book?'Approve, add to buy list':'Approve'} ${K('a')}</button><button class="btn small" ${A('leadAct','parked')} ${T('lead-park')}>Park ${K('p')}</button><button class="btn small" ${A('leadAct','rejected')} ${T('lead-reject')}>Reject ${K('x')}</button><span class="spacer"></span><span class="chip state-${st==='found'?'':st}">${st==='found'?'waiting for you':st}</span></div>`;
  const body = `<div class="ev-body">
    <div class="site" style="margin-bottom:14px"><div class="bar"><i></i><i></i><i></i><span>${esc(L.n.replace(/[ “”:]+/g,'-'))}.example/tre-cime</span></div>
      <div class="body"><div style="font-weight:600;font-size:13px">${esc(L.d)}</div><div class="ln" style="width:92%"></div><div class="ln" style="width:80%"></div><div class="img">picture · topo</div><div class="ln" style="width:60%"></div></div></div>
    ${book}
    <h2 style="margin:${L.book?16:4}px 0 8px">Why “${permLabel[L.pm]}”</h2>
    <div class="facts">${permEv}<div class="r"><div>Rights</div><div>${L.r}${L.r==='copyrighted'?'. Stored privately as evidence; pictures stay out of the curated record.':'. Pictures may appear in the curated record.'}</div></div></div>
    <h2 style="margin:16px 0 8px">Crags this lead mentions</h2>
    ${mapSVG({pins:[{x:556,y:236,p:'src'},{x:452,y:216,p:'src'},{x:331,y:228,p:'src'}]})}
  </div>`;
  return panel('dec', head, body);
}
function booksOverview(){
  const rows = FLAT.map((L,i)=>({L,i})).filter(x=>x.L.g==='Books to buy');
  const head = `<div class="eyebrow">Survey · books to buy · survey-1</div><h1 class="sm">${rows.length} guidebooks to buy</h1>
    <div class="note">Books found by the survey that nobody here owns. Nothing is bought or captured until a person approves it.</div>`;
  const body = `<div class="ev-body"><table class="books" ${T('books-list')}><thead><tr><th>Book</th><th>Edition</th><th class="num">Price</th><th class="num">Covers</th><th class="num">Descents</th><th>State</th></tr></thead><tbody>
    ${rows.map((x,n)=>{const b=x.L.book, st=leadSt(x.i);return `<tr class="bk" ${A('lead',x.i)} ${T('book-'+(n+1))}><td><b>${x.L.n}</b><br><span class="muted small">${x.L.d.split(' · ')[0]}</span><br><button class="linkbtn" ${A('shop','bookshop.example/'+x.L.n.replace(/ /g,'-'))} ${T('book-shop-'+(n+1))}>bookshop.example/${x.L.n.replace(/ /g,'-')} ↗</button></td><td>${b.ed}<br><span class="muted small">${b.note}</span></td><td class="num">${b.price}</td><td class="num">${b.covers}</td><td class="num">${b.desc}</td><td><span class="chip ${st==='approved'?'state-approved':'state-tobuy'}">${st==='approved'?'on buy list':st==='found'?'to decide':st}</span></td></tr>`}).join('')}
    </tbody></table>
    <p class="muted small" style="margin-top:10px">Covers and descents are counts of roster routes, estimated from each publisher’s index pages (sample figures). Books owned: guidebook A, pages 108–131 photographed by Michel.</p>
    <div class="status-card"><b>About €94</b> for all three. guidebook C states descents for 15 of the 28 routes queued for search, the most of any source found so far.</div></div>`;
  return panel('dec', head, body);
}
SCR.survey = () => {
  const counts = {all:FLAT.length, open:FLAT.filter((l,i)=>leadSt(i)==='found').length, books:FLAT.filter(l=>l.g==='Books to buy').length, perm:FLAT.filter(l=>l.pm!=='allowed').length};
  let idx = 0;
  const list = LEADS.map(g => {
    const items = g.items.map(it => ({it, i:idx++})).filter(x => leadVisible(FLAT[x.i], x.i));
    if(!items.length) return '';
    return `<div class="lead-group"><div class="lg-h"><h2>${g.g}</h2><span class="c">${items.length}</span></div>
      ${items.map(({it,i})=>{ const st=leadSt(i); const tk = st==='approved'||st==='captured'?'y':st==='parked'?'p':st==='rejected'?'x':'';
        const bk = it.book ? FLAT.slice(0,i+1).filter(x=>x.book).length : 0;
        return `${it.book?'<div class="lead-wrap">':''}<button class="lead ${i===S.focus.lead&&!(S.leadFilter==='books'&&S.booksOverview)?'on':''} st-${st}" ${A('lead',i)} ${T('lead-'+(i+1))}>
          <span class="tick ${tk}"></span><span><span class="nm" style="display:block">${esc(it.n)}</span><span class="dm" style="display:block">${esc(it.d)}</span></span>
          <span class="chips"><span class="chip lang">${it.l}</span><span class="chip ${it.pm}">${permLabel[it.pm]}</span><span class="chip state-${st}">${st}</span></span></button>${it.book?`<button class="buy linkbtn" ${A('shop','bookshop.example/'+it.n.replace(/ /g,'-'))} ${T('book-buy-'+bk)}>Buy ↗</button></div>`:''}`}).join('')}</div>`;
  }).join('');
  const fl = [['all','All'],['open','To decide'],['books','Books to buy'],['perm','Ask or blocked']];
  const p1 = panel('list',
    `<div class="eyebrow">Survey · survey-1 · nothing is fetched until you approve</div><h1 class="sm">${FLAT.length} leads</h1>
     <div class="filterbar">${fl.map(([k,n])=>`<button class="fchip" aria-pressed="${S.leadFilter===k}" ${A('leadFilter',k)} ${T('lead-filter-'+k)}>${n} <b>${counts[k]}</b></button>`).join('')}</div>`,
    `<div class="addbar"><input placeholder="Paste a link, or drop a photo or a book’s pages" ${T('lead-add-input')} aria-label="Add a link"><button class="btn small" ${A('leadAdd')} ${T('lead-add')}>Add</button></div>${list}`);
  const p2 = (S.leadFilter==='books' && S.booksOverview) ? booksOverview() : leadDetail();
  return {cols:'minmax(380px,1fr) minmax(420px,1.15fr)', html:p1+p2};
};

/* ---------- roster ---------- */
function routeOn(r,i){ return (S.rfilter.mp && r.mp) || S.rtick[i] || (S.rfilter.grade && /V|VI|VII|VIII/.test(r.g) && r.mp) ; }
SCR.roster = () => {
  const f = S.focus.route, R = ROUTES[f];
  const pins = ROUTES.map((r,i)=>({x:r.x, y:r.y, p:'route', off:!routeOn(r,i), on:i===f, a:'route', v:i, test:'roster-pin-'+(i+1), link:'r'+i, aria:r.n+', '+r.c, hit:16,
    label: i===f ? r.n : undefined, tx: i===f ? r.x+40 : undefined, ty: i===f ? r.y+46 : undefined}));
  const p1 = panel('mapp', `<div class="eyebrow">Roster map · ${RID.split('/').pop()}</div>`,
    `<div class="map-wrap">${mapSVG({pins, vb:'290 110 520 400'})}
     <div class="legend"><span class="sw"><svg width="14" height="14"><circle cx="7" cy="7" r="5" fill="var(--text)"/></svg> per-route search on</span><span class="sw"><svg width="14" height="14"><circle cx="7" cy="7" r="5" fill="none" stroke="var(--muted)" stroke-width="1.5"/></svg> crag search only</span><span class="sw"><svg width="18" height="18"><circle cx="9" cy="9" r="7" fill="none" stroke="var(--text)" stroke-width="2"/></svg> selected</span></div>
     <p class="note">Hover a row to light its pin; click a pin to select its route. Positions come from database 1 and OpenStreetMap (sample).</p></div>`);
  const nOn = ROUTES.filter((r,i)=>routeOn(r,i)).length;
  const p2 = panel('list',
    `<div class="eyebrow">Roster · roster-1 · 3 databases + OSM</div><h1 class="sm">212 routes on 19 crags</h1>
     <div class="filterbar"><span class="muted small">Per-route search for</span>
      <button class="fchip" aria-pressed="${S.rfilter.mp}" ${A('rfilter','mp')} ${T('roster-filter-mp')}>Multi-pitch</button>
      <button class="fchip" aria-pressed="${S.rfilter.grade}" ${A('rfilter','grade')} ${T('roster-filter-grade')}>Grade ≥ V</button>
      <button class="fchip" aria-pressed="${S.rfilter.two}" ${A('rfilter','two')} ${T('roster-filter-two')}>Has 2+ sources</button>
      <span class="spacer"></span><span class="small"><b>${nOn}</b> of 16 shown pass</span></div>`,
    `<table class="tbl"><thead><tr><th style="width:44px">Search</th><th>Route</th><th>Crag</th><th>Grade</th><th class="num">Pitches</th><th class="num">Sources</th></tr></thead>
     <tbody>${ROUTES.map((r,i)=>`<tr class="rrow ${routeOn(r,i)?'':'off'} ${i===f?'on':''}" data-link="r${i}" ${A('route',i)} ${T('roster-route-'+(i+1))}>
       <td><span class="cell"><span class="tick ${routeOn(r,i)?'y':''}"></span></span></td><td><span class="cell"><b style="font-weight:${routeOn(r,i)?600:400}">${r.n}</b></span></td><td><span class="cell">${r.c}</span></td><td><span class="cell mono">${r.g}</span></td><td class="num"><span class="cell">${r.p}</span></td><td class="num"><span class="cell">${r.s}</span></td></tr>`).join('')}
     <tr class="off"><td></td><td colspan="5"><span class="cell">+ 196 more · crag-level search already ran for all 19 crags</span></td></tr></tbody></table>`);
  const p3 = panel('dec',
    `<div class="eyebrow">Route ${f+1} · ${R.c}</div><h1 class="sm">${R.n}</h1>`,
    `<div class="pad">
      <div class="kv" style="margin-top:0"><div class="l">Grade</div><div>${R.g} <span class="muted">UIAA, as stated</span></div><div class="l">Pitches</div><div>${R.p}</div><div class="l">Sources</div><div>${R.s} records</div><div class="l">Per-route search</div><div>${routeOn(R,f)?(R.mp?'on, passes the multi-pitch filter':'on, ticked by hand'):'off, crag search only'}</div></div>
      ${R.mp?'':`<button class="btn small" ${A('rtick',f)} ${T('roster-tick')}>${S.rtick[f]?'Untick':'Tick'} for per-route search ${K('space')}</button>`}
      ${R.draft?`<div class="status-card"><div class="eyebrow">Where it is now</div><div style="margin-top:4px">${R.draft}</div>${R.rev?`<button class="btn small primary" style="margin-top:8px" ${A('openDraft')} ${T('roster-open-draft')}>Open the draft in Review</button>`:''}</div>`:''}
      <div class="status-card"><div class="eyebrow">Search queue</div><div style="margin-top:4px">28 routes · about 84 searches · confirm in Capture</div><button class="btn small" style="margin-top:8px" ${A('toQueue')} ${T('roster-to-queue')}>Open the search queue</button></div>
    </div>`);
  return {cols:'minmax(320px,1fr) minmax(400px,1.1fr) minmax(270px,320px)', html:p1+p2+p3};
};

/* ---------- capture ---------- */
SCR.capture = () => {
  const c = S.cap;
  const p1 = panel('list', `<div class="eyebrow">Capture · capture-2, capture-3</div><h1 class="sm">61 of 180 pages</h1>`,
    `<div>${CAPS.map(x=>{const st = x.id==='recipe'&&S.recipeOk?'done':x.id==='queue'&&S.queueOn?'running':x.st;
      return `<button class="lead ${c===x.id?'on':''}" ${A('cap',x.id)} ${T('capture-item-'+x.id)}><span class="g" style="display:inline-grid">${glyph(st==='done'?'done':st==='running'?'running':'need')}</span><span><span class="nm" style="display:block">${x.t}</span><span class="dm" style="display:block">${x.d}</span></span><span class="chip">${st==='need'?'needs you':st}</span></button>`}).join('')}</div>`);
  let p2, p3;
  if(c==='recipe'){
    const sm = SAMPLES[S.sample];
    const imgs = Array.from({length:Math.min(sm.imgs,3)},(_,i)=>`<div class="img">picture ${i+1}</div>`).join('')+(sm.imgs>3?`<div class="muted" style="font-size:11px">+ ${sm.imgs-3} more pictures</div>`:'');
    p2 = panel('ev', `<div class="eyebrow">Original beside capture</div><div class="samples" style="margin-top:8px">${SAMPLES.map((s,i)=>`<button class="btn small ${i===S.sample?'primary':''}" ${A('sample',i)} ${T('capture-sample-'+(i+1))}>Sample ${i+1} ${K(i+1)}</button>`).join('')}</div>`,
      `<div class="ev-body"><div class="cmp">
        <div><h4>Original page</h4><div class="site"><div class="bar"><i></i><i></i><i></i><span>${sm.url}</span></div><div class="body"><div style="font-weight:700;font-size:13px;margin-bottom:6px">${sm.t}</div><div class="ln" style="width:95%"></div><div class="ln" style="width:85%"></div>${imgs}<div class="ln" style="width:70%"></div></div></div></div>
        <div><h4>Captured · capture-2</h4><div class="site"><div class="bar"><span style="margin:0">capture/local-blog-a/p-04${12+S.sample}/</span></div>
          <ul class="files"><li><span>page.html</span><span class="mono muted">${sm.kb} KB raw</span></li><li><span>text.txt</span><span class="mono muted">derived</span></li>
          ${Array.from({length:Math.min(sm.got,3)},(_,i)=>`<li><span>image-${i+1}.jpg</span><span class="mono muted">kept</span></li>`).join('')}
          ${sm.got<sm.imgs?`<li class="bad"><span>${sm.imgs-sm.got} gallery pictures</span><span class="mono">not captured</span></li>`:''}</ul></div>
          <div class="capture" style="margin-top:10px;font-size:12.5px;padding:10px 12px"><span class="muted mono" style="font-size:10px">text.txt, first lines</span><br>${sm.first}</div></div>
      </div></div>`);
    p3 = panel('dec', `<div class="eyebrow">Capture · recipe for one site · recipe-2</div><h1 class="sm">local blog A</h1><div class="lineage mono"><span>recipe-2</span><span>61 pages waiting</span></div>`,
      `<div class="form"><div class="recipe"><b>start</b>     /tag/tre-cime/
<b>follow</b>    links matching /20\\d\\d/\\d\\d/*
<b>pages</b>     posts tagged “vie lunghe”
<b>images</b>    every picture in the post body
<b>files</b>     linked .pdf and .gpx
<b>limit</b>     1 page every 4 s</div>
       <p class="muted small" style="margin:8px 0 12px">A recipe chooses which pages to fetch. It never drops content from a page.</p>
       <h2 style="margin-bottom:6px">Checks on 3 samples</h2>
       <div class="check"><span class="s ok">✓</span><span>Sample 1: page and 3 of 3 pictures</span></div>
       <div class="check"><span class="s ok">✓</span><span>Sample 2: page and 5 of 5 pictures</span></div>
       <div class="check"><span class="s bad">!</span><span><b>Sample 3: 2 of 9 pictures.</b> The gallery loads its pictures by script. Send back with a note, or approve and accept the gap.</span></div></div>`,
      `<button class="btn primary" ${A('recipeOk')} ${T('recipe-approve')}>${S.recipeOk?'Approved':'Approve recipe'} ${K('a')}</button><button class="btn" ${A('recipeBack')} ${T('recipe-send-back')}>Send back ${K('x')}</button>`);
  } else if(c==='queue'){
    const q = ROUTES.filter(r=>r.mp).slice(0,12);
    p2 = panel('ev', `<div class="eyebrow">Routes in the queue · from the roster filter</div><h1 class="sm">28 routes</h1>`,
      `<table class="tbl"><thead><tr><th>Route</th><th>Crag</th><th>Why</th><th class="num">Searches</th></tr></thead><tbody>
       ${q.map(r=>`<tr><td><span class="cell"><b>${r.n}</b></span></td><td><span class="cell">${r.c}</span></td><td><span class="cell muted">multi-pitch</span></td><td class="num"><span class="cell">3</span></td></tr>`).join('')}
       <tr class="off"><td colspan="4"><span class="cell">+ 12 more by filter · 4 ticked by hand on the roster</span></td></tr></tbody></table>`);
    p3 = panel('dec', `<div class="eyebrow">Capture · search by name</div><h1 class="sm">Confirm search queue</h1>`,
      `<div class="pad"><div class="big">about 84<small>searches</small></div>
       <div style="margin-top:6px;color:var(--text-2)">of <b>300</b> left this month on the search service</div>
       <div class="kv"><div class="l">Routes</div><div>28 (24 by filter, 4 by hand)</div><div class="l">Languages</div><div>Italian, German, English</div><div class="l">Per route</div><div>3 searches, one per language</div><div class="l">Daily limit</div><div>40</div></div>
       <div class="days"><div class="day today"><div class="dn">Wed 2 Dec</div><div class="dc">40</div><div class="db"><i style="width:${S.queueOn?35:0}%"></i></div></div><div class="day"><div class="dn">Thu 3 Dec</div><div class="dc">40</div><div class="db"><i style="width:0"></i></div></div><div class="day"><div class="dn">Fri 4 Dec</div><div class="dc">4</div><div class="db"><i style="width:0"></i></div></div><div class="day" style="border-style:dashed"><div class="dn">left after</div><div class="dc" style="color:var(--muted)">216</div></div></div>
       <p class="note">Pages found become leads on the route they were searched for. You approve them in Survey before anything is captured.</p>
       ${S.queueOn?`<p class="mono muted">capture-3 · 14 of 40 today · pauses at the daily limit</p>`:''}</div>`,
      `<button class="btn primary" ${A('queueStart')} ${T('queue-start')}>${S.queueOn?'Queue running':'Start queue'} ${K('a')}</button><button class="btn" ${A('go','roster')} ${T('queue-edit-roster')}>Edit on the roster</button>`);
  } else {
    const x = CAPS.find(y=>y.id===c);
    p2 = panel('ev', `<div class="eyebrow">Captured</div><h1 class="sm">${x.t}</h1>`,
      `<div class="ev-body"><div class="site"><div class="bar"><span style="margin:0">capture/${c}/</span></div><ul class="files"><li><span>raw files as fetched</span><span class="mono muted">kept</span></li><li><span>derived text</span><span class="mono muted">rebuildable</span></li><li><span>pictures</span><span class="mono muted">kept, private</span></li></ul></div>
       <p class="note" style="margin-top:12px">${x.d}. Raw captures stay private; they never reach the public site.</p></div>`);
    p3 = panel('dec', `<div class="eyebrow">Capture</div><h1 class="sm">Nothing to decide</h1>`, `<div class="pad note">This source is ${x.st==='running'?'still being captured':'captured'}. Its pages move on to Extract by themselves.</div>`);
  }
  return {cols:'minmax(240px,280px) minmax(0,1.2fr) minmax(330px,390px)', html:p1+p2+p3};
};

/* ---------- extract ---------- */
SCR.extract = () => {
  const f = S.focus.extract, R = RECORDS[f];
  const p1 = panel('list', `<div class="eyebrow">Extract · extract-3 · running</div><h1 class="sm">23 of 61 pages</h1><div class="note">An agent turns each captured page into a native record. Nothing here needs a person.</div>`,
    `<div>${RECORDS.map((r,i)=>`<button class="lead ${i===f?'on':''}" ${A('extract',i)} ${T('extract-record-'+(i+1))}><span class="g" style="display:inline-grid">${glyph(r.st==='done'?'done':r.st==='running'?'running':'waiting')}</span><span><span class="nm" style="display:block">${r.route}</span><span class="dm" style="display:block">${r.src} · ${r.ref}</span></span><span class="chip lang">${r.l}</span></button>`).join('')}</div>`);
  const rows = f===2
    ? [['name','Spigolo Giallo','Spigolo Giallo'],['grade','VI+','VI+'],['length','330m','330 m'],['pitches','not stated','pitch list P1…P13 present'],['descent','not stated','']]
    : f===0 ? [['name','Gelbe Kante','Gelbe Kante (Spigolo Giallo)'],['length','ca. 300 m','Wandhöhe ca. 300 m'],['pitches','12','12 SL'],['grade','VI','VI'],['descent','quote kept, no value','über den Normalweg abseilen; erste Abseilstelle am Gipfelgrat']]
    : [['name','Spigolo Giallo','Spigolo Giallo, agosto 2023'],['length','circa 350 m','sviluppo di circa 350 m'],['pitches','14','14 tiri'],['grade','VI/VI+','VI/VI+ (un passo)'],['descent','quote kept, no value','sei calate da 25 m, poi a piedi lungo il canalone']];
  const p2 = panel('ev', `<div class="eyebrow">Native record · ${R.src} · ${R.ref}</div><h1 class="sm">${R.route}</h1><div class="lineage mono"><span>extract/${R.src.replace(/ /g,'-')}/${R.ref}.json</span><span>extract-3</span></div>`,
    `<div class="ev-body">${R.st!=='done'?`<div class="status-card">${R.st==='running'?'Extraction is running on this page.':'Queued. The agent reaches this page after the current batch.'} Sample fields below show the shape.</div>`:''}
      <table class="dbtable"><thead><tr><th>Field</th><th>Value, in the source’s language</th><th>Quote</th></tr></thead><tbody>${rows.map(r=>`<tr><th>${r[0]}</th><td>${r[1]==='not stated'?'<span class="muted">not stated, left empty</span>':r[1]}</td><td class="quote">${r[2]?`“${r[2]}”`:''}</td></tr>`).join('')}</tbody></table>
      <p class="note" style="margin-top:10px">Values stay in the source’s language until Normalise. Descent text is kept only as a quote; no agent turns it into a value.</p></div>`);
  return {cols:'minmax(280px,340px) minmax(0,1fr)', html:p1+p2};
};

/* ---------- match ---------- */
SCR.match = () => {
  const f = S.focus.match, G = GROUPS[f], st = S.groupState[f];
  const p1 = panel('list', `<div class="eyebrow">Match · match-1 · threshold 0.75</div><h1 class="sm">${GROUPS.length} proposed groups</h1>`,
    GROUPS.map((g,i)=>{const s=S.groupState[i];
      return `${g.manual?`<div class="threshold">Below 0.75 · map by hand</div>`:''}<button class="mg ${i===f?'on':''}" ${A('grp',i)} ${T('match-group-'+(i+1))}>
        <span><span class="score" style="display:block">${g.s.toFixed(2)}<small>score</small></span><span class="sbar" style="display:block"><i style="width:${g.s*100}%"></i></span></span>
        <span><span class="names" style="display:block">${g.recs.map(r=>r[1]).join(' <span>·</span> ')}</span>
        <span class="st" style="display:block">${s==='ok'?'<span class="chip state-confirmed">confirmed by Michel</span>':s==='no'?'<span class="chip state-rejected">rejected</span>':s==='mapped'?'<span class="chip state-confirmed">mapped by Michel</span>':'<span class="chip">waiting</span>'}</span></span></button>`}).join(''));
  const pins = G.manual
    ? [{x:470,y:262,p:'src',label:'database 1',tx:380,ty:320,anchor:'end'},{x:478,y:270,p:'src',label:'guidebook A',tx:380,ty:342,anchor:'end'}]
    : [{x:566,y:286,p:'src',label:'database 1',tx:470,ty:320,anchor:'end'},{x:574,y:294,p:'src',label:'guidebook A (topo)',tx:470,ty:342,anchor:'end'},{x:600,y:330,p:'none',label:'local blog A: none stated',tx:470,ty:364,anchor:'end'}];
  const p2 = panel('ev', `<div class="eyebrow">Records in this group · extract-3</div><h1 class="sm">${G.name}</h1>`,
    `<div class="ev-body"><table class="cmp-table"><thead><tr><th></th>${G.recs.map(r=>`<th>${r[0]} <span class="chip lang">${r[2]}</span></th>`).join('')}</tr></thead><tbody>
      ${G.rows.map(r=>`<tr><th>${r[0]}</th>${r[1].map(v=>`<td class="${r[2]?'diff':''}">${v}</td>`).join('')}</tr>`).join('')}</tbody></table>
      ${G.manual?`<p class="quote" style="margin-top:12px"><span class="src-tag">local blog A · p-0431</span> “<mark class="q">Abbiamo concatenato lo Spigolo Dibona e lo Spigolo Giallo</mark> in una lunga giornata.”</p>`:''}
      <h2 style="margin:16px 0 8px">Start points stated by each record</h2>${mapSVG({pins, vb:'250 130 520 320'})}${LEGEND}</div>`);
  const decided = st ? `<div class="status-card">This group is <b>${st==='ok'?'confirmed':st==='no'?'rejected':'mapped by hand'}</b>. Change it with the buttons below.</div>` : '';
  const body = G.manual
    ? `<div class="pad"><div class="row"><div class="score" style="font-size:32px">${G.s.toFixed(2)}</div><span class="human-only">HUMAN ONLY</span></div>
       <ul class="reasons">${G.why.map(w=>`<li>${w}</li>`).join('')}${G.neg.map(w=>`<li class="neg">${w}</li>`).join('')}</ul>
       <div class="warn-banner">Below the threshold. The matcher will not group these records; say where each one belongs.</div>
       ${G.recs.map((r,j)=>{const cur = (S.mapping[f]||{})[j] ?? (j<2?0:3); return `<div class="mapping"><label for="mp${j}">${r[1]} <span class="muted">· ${r[0]}</span></label><select id="mp${j}" data-in="map" data-j="${j}" ${T('match-map-'+(j+1))}>${MAP_OPTS.map((o,k)=>`<option value="${k}" ${k===cur?'selected':''}>${o}</option>`).join('')}</select></div>`}).join('')}
       ${decided}</div>`
    : `<div class="pad"><div class="row"><div class="score" style="font-size:32px">${G.s.toFixed(2)}</div><span class="muted small">above the 0.75 threshold</span><span class="spacer"></span><span class="human-only">HUMAN ONLY</span></div>
       <h2 style="margin:14px 0 4px">Why the matcher grouped them</h2>
       <ul class="reasons">${G.why.map(w=>`<li>${w}</li>`).join('')}${G.neg.map(w=>`<li class="neg">${w}</li>`).join('')}</ul>
       <p class="note">Confirming makes one draft from these records. Differences in values are decided later, in Review.</p>${decided}</div>`;
  const stWord = st==='ok'?'Confirmed':st==='no'?'Rejected':'Mapped by hand';
  const foot = st
    ? `<span class="done-lab" ${T('match-decided')}>✓ ${stWord} by Michel</span><button class="btn" ${A('grpUndo',f)} ${T('match-undo')}>Undo ${K('u')}</button><span class="spacer"></span><button class="btn primary" ${A('grpNext')} ${T('match-next')} id="matchNext">Next group ${K('j')}</button>`
    : G.manual
    ? `<button class="btn primary" ${A('grpMap')} ${T('match-map-save')}>Save mapping ${K('a')}</button><button class="btn" ${A('grpNo')} ${T('match-reject')}>Reject group ${K('x')}</button>`
    : `<button class="btn primary" ${A('grpOk')} ${T('match-confirm')}>Confirm ${K('a')}</button><button class="btn" ${A('grpNo')} ${T('match-reject')}>Reject ${K('x')}</button><span class="spacer"></span><button class="btn ghost small" ${A('grpNext')} ${T('match-next')}>Next ${K('j')}</button>`;
  const p3 = panel('dec', `<div class="eyebrow">Group ${f+1} of ${GROUPS.length} · decision</div><h1 class="sm">${G.manual?'Map by hand':'Same route?'}</h1>`, body, foot);
  return {cols:'minmax(290px,350px) minmax(0,1fr) minmax(320px,380px)', html:p1+p2+p3};
};

/* ---------- normalise ---------- */
SCR.normalise = () => {
  const f = S.focus.norm, D = DRAFTS[f];
  const p1 = panel('list', `<div class="eyebrow">Normalise · normalise-2 · done</div><h1 class="sm">28 drafts</h1><div class="note">Code converts units and grades; one model call translates. Originals stay beside every value.</div>`,
    `<div>${DRAFTS.map((d,i)=>`<button class="lead ${i===f?'on':''}" ${A('norm',i)} ${T('normalise-draft-'+(i+1))}><span class="g" style="display:inline-grid">${glyph('done')}</span><span><span class="nm" style="display:block">${d.n}</span><span class="dm" style="display:block">${d.c}</span></span><span class="chip">${d.st}</span></button>`).join('')}</div>`);
  const tr = S.normTr;
  const rows = [
    ['Length','guidebook A','ca. 300 m','wall height approx. 300 m','300 m','metres already; “ca.” kept as approximate'],
    ['Length','local blog A','circa 350 m','about 350 m','350 m','metres already'],
    ['Grade','local blog A','VI/VI+ (un passo)','VI/VI+ (one move)','VI/VI+ UIAA','ladder 17–18 · British technical ≈ 5b, approximate'],
    ['Pitch count','database 1','pitch list P1…P13','','13 <span class="chip counted">counted · not stated</span>','complete list 1 to 13, no gaps or repeats; counted by code'],
    ['Descent','local blog A','sei calate da 25 m','six abseils of 25 m','<span class="muted">no value</span>','descent is never normalised into a value; it waits for a person in Review']
  ];
  const p2 = panel('ev', `<div class="eyebrow">Draft · draft/${D.c.toLowerCase().replace(/ /g,'-')}/${D.n.toLowerCase().replace(/ /g,'-')}.json</div><h1 class="sm">${D.n}</h1>
     <div class="row" style="margin-top:6px"><button class="trbtn" aria-pressed="${tr}" ${A('normTr')} ${T('normalise-translate')}>${tr?'Hide':'Show'} machine translation</button><span class="muted small">${f?'Sample: every draft is drawn with the Spigolo Giallo fields.':''}</span></div>`,
    `<div class="ev-body"><table class="dbtable"><thead><tr><th>Field</th><th>As stated</th><th>Normalised</th><th>How</th></tr></thead><tbody>
      ${rows.map(r=>`<tr><th>${r[0]}<br><span class="muted small">${r[1]}</span></th><td class="quote">“${r[2]}”${tr&&r[3]?`<span class="tr"><b>MACHINE</b> ${r[3]}</span>`:''}</td><td><b>${r[4]}</b></td><td class="muted small">${r[5]}</td></tr>`).join('')}</tbody></table></div>`);
  return {cols:'minmax(280px,340px) minmax(0,1fr)', html:p1+p2};
};

/* ---------- review ---------- */
function fieldDecided(i){ return S.field[i]!==undefined ? S.field[i] : null; }
function evFor(){
  if(S.zone==='descent'){ const k=S.dFocus; return (k==='line'||k==='anchors')?'map':(k==='rope'?'S':(k==='abseils'?'B':'A')); }
  const k = FIELDS[S.focus.field].k;
  if(k==='approach') return 'map';
  if(k==='pitches') return 'C';
  if(k==='length'||k==='grade') return 'B';
  return 'A';
}
function hlTag(){ return S.zone==='descent' ? 'descent' : FIELDS[S.focus.field].k; }
function hl(tags,txt){ return tags.split(',').includes(hlTag()) ? `<mark class="q">${txt}</mark>` : txt; }
const LANGN = {it:'Italian', de:'German', en:'English', fr:'French'};
function pushUndo(label, fn){ S.undo.push({label, fn}); if(S.undo.length>20) S.undo.shift(); }
const TR_LABEL = 'Machine translation, a reading aid that may be wrong';
function trBlock(txt){ return S.evTr ? `<div class="trans"><b>${TR_LABEL}:</b> ${txt}</div>` : ''; }
function trP(txt){ return S.evTr ? `<span class="trp"><b>machine translation, may be wrong:</b> ${txt}</span>` : ''; }
function trToggle(){ return `<button class="trbtn" aria-pressed="${S.evTr}" ${A('evTr')} ${T('evidence-translate')}>${S.evTr?'Hide':'Show'} machine translation</button>`; }
function evidence(tab){
  const k = hlTag();
  if(tab==='map'){
    const desc = S.zone==='descent';
    return `<div class="ev-meta"><span>Map features for this route</span><span class="mono">OpenStreetMap paths shown as a guide</span></div>
    ${mapSVG({vb:'150 150 620 360', pins:[
      {x:185,y:467,p:'src',label:'parking · database 1',tx:300,ty:488,on:!desc},
      {x:566,y:286,p:'src',label:'start · guidebook A',tx:640,ty:338,on:!desc},
      {x:557,y:214,p:'cur',label:'top-out · Michel',tx:640,ty:180,on:desc},
      {x:531,y:232,p:'src',label:'abseil 1 · guidebook A',tx:420,ty:300,anchor:'end',on:desc},
      {x:518,y:262,p:'none',label:'abseils 2–6: not placed',tx:420,ty:322,anchor:'end'}
    ], lines:[
      {d:'M200,468 C220,452 235,445 250,440 C320,430 400,420 470,412 C530,406 570,404 600,400',p:'src',on:!desc},
      {d:'M600,400 C592,360 580,320 566,290',p:'cur',on:!desc,label:'scree to start · Michel',lx:604,ly:372},
      {d:'M531,232 C522,250 515,270 512,300 C508,340 500,380 490,410',p:'cur',on:desc,label:'descent line · Michel',lx:400,ly:372}
    ]})}${LEGEND}
    <div class="trans" style="margin-top:12px"><b>Highlighted:</b> ${desc?'descent features. The descent line and top-out were drawn by Michel; abseil 1 comes from the guidebook A topo. Anchors 2–6 have no source, so nothing is drawn.':'parking and approach. Path 101 follows the OpenStreetMap footpath; the scree line to the start was drawn by Michel.'}</div>`;
  }
  if(tab==='A'){
    const s = SRC.A;
    return `<div class="ev-meta"><span class="chip lang">de</span><span>${s.kind}</span><span>${s.rights}</span><span class="mono">${s.cap}</span><span class="spacer"></span>${trToggle()}</div>
    <div class="page-photo ${S.evTr?'with-tr':''}"><span class="pg">112</span><div class="cols"><div>
      <h5>Gelbe Kante (Spigolo Giallo)</h5><p style="font-size:12px;font-style:italic">Comici, Varale, Zanutti 1933</p>
      <p>${hl('length','Wandhöhe ca. 300 m')}, ${hl('pitches','12 SL')}, ${hl('grade','VI')}. Kühne Kletterei an der gelben Kante, im mittleren Teil überhängend.${trP('Wall height approx. 300 m, 12 pitches, VI. Bold climbing on the yellow edge, overhanging in the middle section.')}</p>
      <p>Zustieg: von der Lavaredohütte über Geröll zum Einstieg rechts der Kante, 30 Min.${trP('Approach: from the Lavaredo hut over scree to the start right of the edge, 30 min.')}</p>
      <p>${hl('pitch','6. SL: Quergang nach links an die Kante, dann steil gerade hinauf (VI), 35 m.')}${trP('Pitch 6: traverse left to the edge, then straight up steeply (VI), 35 m.')}</p>
      <p>Abstieg: ${hl('descent','über den Normalweg abseilen; erste Abseilstelle am Gipfelgrat, Ringhaken links.')}${trP('Descent: abseil down the normal route; first abseil point on the summit ridge, ring peg on the left.')}</p></div>
      <svg viewBox="0 0 150 260" style="width:100%;height:auto" aria-label="Topo drawing (sample)"><path d="M70,255 L60,215 L72,180 L62,150 L78,120 L70,95 L84,70 L76,45 L88,20" fill="none" stroke="#2A2723" stroke-width="1.8"/>
        ${[[60,215],[72,180],[62,150],[78,120],[70,95],[84,70],[76,45]].map((p,i)=>`<circle cx="${p[0]}" cy="${p[1]}" r="3.5" fill="#F3EFE6" stroke="#2A2723"/><text x="${p[0]-14}" y="${p[1]+3}" font-size="8" fill="#2A2723">${i+1}</text>`).join('')}
        <text x="96" y="252" font-size="8" fill="#6A645A">Einstieg</text></svg></div></div>
    ${S.zone==='descent'?`<button class="linkbtn" ${A('dShowMap')} ${T('descent-show-map')}>Show descent on the map ›</button>`:''}`;
  }
  if(tab==='B'){
    const s = SRC.B;
    return `<div class="ev-meta"><span class="chip lang">it</span><span>${s.kind} · captured 24 Nov</span><span>${s.rights}</span><span class="mono">${s.cap}</span><span class="spacer"></span>${trToggle()}</div>
    <div class="capture"><h4>Spigolo Giallo, agosto 2023</h4><div class="by">local blog A · post p-0412 · sample text</div>
      <p>Salita del 2023 allo Spigolo Giallo. La via ha uno ${hl('length','sviluppo di circa 350 m')}, con ${hl('pitches','14 tiri')}. Il passo chiave è sul sesto tiro, ${hl('grade,pitch','VI/VI+ su roccia gialla e strapiombante')}.${trP('A 2023 ascent of Spigolo Giallo. The route is about 350 m long, with 14 pitches. The crux is on the sixth pitch, VI/VI+ on yellow, overhanging rock.')}</p>
      <p>Parcheggio al Rifugio Auronzo (strada a pedaggio). Dal rifugio si segue il sentiero 101 fino al Rifugio Lavaredo e poi si sale il ghiaione.${trP('Parking at Rifugio Auronzo (toll road). From the hut follow path 101 to Rifugio Lavaredo, then go up the scree.')}</p>
      <p>Discesa: dalla cima si scende per la via normale ${hl('descent','con sei calate da 25 m')}, poi a piedi lungo il canalone fino al sentiero 101.${trP('Descent: from the summit go down the normal route with six abseils of 25 m, then on foot down the gully to path 101.')}</p></div>
    ${S.zone==='descent'?`<button class="linkbtn" ${A('dShowMap')} ${T('descent-show-map')}>Show descent on the map ›</button>`:''}`;
  }
  if(tab==='S'){
    return `<div class="ev-meta"><span class="chip lang">en</span><span>${SRC.S.kind}</span><span>own</span><span class="mono">${SRC.S.cap}</span></div>${sketchSVG(false)}
    <p class="note">Dan’s drawing after a 2019 ascent. Its labels are in English; nothing to translate.</p>`;
  }
  const s = SRC.C;
  const r = (f,v,t) => `<tr class="${t&&t.split(',').includes(k)?'hl':''}"><th>${f}</th><td>${v}</td></tr>`;
  return `<div class="ev-meta"><span class="chip lang">en</span><span>${s.kind}</span><span>${s.rights}</span><span class="mono">${s.cap}</span></div>
  <table class="dbtable">${r('name','Spigolo Giallo')}${r('crag','Cima Piccola')}${r('grade','VI+','grade')}${r('length','330m','length')}
   ${r('pitches','<span class="muted">no total field</span>','pitches')}${r('pitch list','P1 IV · P2 V · P3 V+ · P4 V · P5 VI- · P6 VI+ · P7 V · P8 V+ · P9 V · P10 IV+ · P11 IV · P12 IV · P13 III','pitches')}
   ${r('parking','Auronzo hut car park (toll road)','approach')}${r('lat, lon','46.6136, 12.3010','approach')}${r('descent','<span class="muted">—</span>','descent')}</table>
  <p class="muted small">database 1 states no descent and no pitch total. Its pitch list runs 1 to 13 with no gaps or repeats, so code counted 13; the record marks that total as <b>counted, not stated</b>.</p>`;
}
function sketchSVG(pick){
  return `<div class="sketch"><svg viewBox="0 0 420 300" aria-label="Descent sketch drawing (sample)">
    <rect width="420" height="300" fill="#F4F2EA"/>
    <path d="M40,280 C70,200 100,140 150,60 L200,40 L240,70" stroke="#333" stroke-width="2" fill="none"/>
    <path d="M200,40 L210,90 L222,130 L232,170 L240,210 L250,240" stroke="#a11" stroke-width="1.6" stroke-dasharray="5 4" fill="none"/>
    ${[[170,58],[210,90],[222,130],[232,170],[240,210]].map((p,i)=>`<circle cx="${p[0]}" cy="${p[1]}" r="5" fill="none" stroke="#a11" stroke-width="1.6"/><text x="${p[0]+9}" y="${p[1]+4}" font-size="11" fill="#a11" font-family="Georgia">A${i+1}</text>`).join('')}
    <path d="M250,240 C290,262 330,270 380,272" stroke="#333" stroke-width="1.4" stroke-dasharray="2 3" fill="none"/>
    <text x="300" y="290" font-size="11" fill="#333" font-family="Georgia">gully → 101</text>
    <text x="150" y="30" font-size="11" fill="#333" font-family="Georgia">summit ridge</text>
    <text x="20" y="22" font-size="10" fill="#6A645A" font-family="Georgia">sketch · sample</text>
    ${pick?DPIC.map((r,i)=>`<rect class="reg ${S.pick&&S.pick.sel===i?'on':''}" x="${r.x}" y="${r.y}" width="${r.w}" height="${r.h}" rx="4" ${A('dp',i)} ${T('descent-picture-'+i)} role="button" aria-label="Mark: ${r.d}"/>`).join(''):''}
  </svg></div>`;
}
function pickPanel(){
  const P = S.pick, row = S.ledger.find(r=>r.k===P.row);
  if(P.mode==='picture'){
    return `<div class="pickbar"><span>Mark the part of a picture that shows <b>${row.f.toLowerCase()}</b>. Nothing is marked for you.</span><span class="spacer"></span><button class="btn small" ${A('dcancel')} ${T('descent-pick-cancel')}>Cancel</button></div>
      <div class="pn-b"><div class="ev-body"><div class="ev-meta"><span>${SRC.S.n}</span><span>own</span><span class="mono">${SRC.S.cap}</span></div>${sketchSVG(true)}
      <p class="note">${P.sel!=null?'Marked: '+DPIC[P.sel].d+'. Now type the fact in the ledger.':'Click a region of the sketch.'}</p></div></div>`;
  }
  const bySrc = ['A','B'].map(s => {
    const qs = DQ.map((q,i)=>({q,i})).filter(x=>x.q.s===s);
    return `<div class="qsrc"><div class="h"><span class="chip lang">${SRC[s].l}</span><span>${qs[0].q.ref}</span><span class="mono">${SRC[s].cap}</span></div>
      <div class="qlines" tabindex="-1" role="group" aria-label="Statements in the source. Nothing is selected. Press down arrow to move to a statement, Enter to record it.">${qs.map(({q,i})=>`<button class="qline" ${A('dq',i)} ${T('descent-quote-'+i)}><span class="qt">“${q.t}”</span>${S.evTr?`<span class="trp"><b>machine translation, may be wrong:</b> ${q.tr}</span>`:''}<span class="qhint">Record these words</span></button>`).join('')}</div></div>`;
  }).join('');
  return `<div class="pickbar"><span>Click the statement that says <b>${row.f.toLowerCase()}</b>. Its own words become the fact, in its language, with its source. Nothing is pre-selected or ranked.</span><span class="spacer"></span><button class="btn small" ${A('dcancel')} ${T('descent-pick-cancel')}>Cancel</button></div>
    <div class="pn-b"><div class="ev-body"><div class="ev-meta"><span>Every descent statement in the captured sources, in page order</span><span class="spacer"></span>${trToggle()}</div>${bySrc}
    <div class="qsrc"><div class="h"><span class="chip lang">en</span><span>database 1 · r-88213</span></div><p class="muted">States no descent.</p></div></div></div>`;
}
function dispute(i){
  const F = FIELDS[i], d = fieldDecided(i), on = S.zone==='fields' && S.focus.field===i, trOn = S.trOpen[F.k];
  const picked = j => d==='both' ? (j===0||j===1) : d===j;
  return `<div class="fld ${on?'on':''}" ${T('review-field-'+F.k)}>
    <button class="fld-h" ${A('fld',i)} ${T('review-field-'+F.k+'-focus')}><h3>${F.name}</h3>${d===null?'<span class="disp-badge">sources differ</span>':'<span class="ok-badge">decided</span>'}<span class="spacer"></span><span class="agree">${d===null?'sources: 0 of 3 agree':'decided · sources: 0 of 3 agree'}</span></button>
    <div class="opts">${F.opts.map((o,j)=>{const s=SRC[o[0]]; return `<button class="opt ${picked(j)?'picked':''}" ${A('pick',i+':'+j)} ${T('review-field-'+F.k+'-pick-'+(j+1))}>
      ${K(j+1)}<span class="val">${o[1]}</span>
      <span class="orig">${o[4]?`<span class="chip counted">counted · not stated</span><span class="counted-note" style="display:block">${s.n} lists pitches 1 to 13 with no gaps; code counted them. The source never states a total.</span>`:`“${o[2]}”`}${trOn&&o[3]?`<span class="tr"><b>MACHINE</b> ${o[3]}</span>`:''}</span>
      <span class="who">${s.n} <span class="chip lang" style="font-size:9px;line-height:14px">${s.l}</span><br><span class="mono" style="color:var(--cur);font-size:10px">${s.cap.split('/').pop()}</span></span></button>`}).join('')}</div>
    ${d!==null?`<div class="decided"><button class="trbtn undo" ${A('fldUndo',i)} ${T('review-field-'+F.k+'-undo')}>Undo</button><span class="lab">Record holds</span>${d==='both'?`<span class="val-pill">${F.opts[0][1]} <small>per ${SRC[F.opts[0][0]].n}</small></span><span class="val-pill">${F.opts[1][1]} <small>per ${SRC[F.opts[1][0]].n}</small></span>`:d==='own'?`<span class="val-pill" style="border-color:var(--cur-line)">${esc(S.own[i])} <small>entered by Michel</small></span>`:`<span class="val-pill">${F.opts[d][1]} <small>per ${SRC[F.opts[d][0]].n}${F.opts[d][4]?', counted':''}</small></span>`}</div>`:''}
    ${F.note?`<div class="muted small" style="margin-top:6px">${F.note}</div>`:''}
    ${S.ownOpen===i?`<div class="ownin"><input placeholder="Your value, saved as entered by curator" data-in="own" ${T('review-field-'+F.k+'-own-input')} aria-label="Own value for ${F.name}"><button class="btn small" ${A('ownSave',i)} ${T('review-field-'+F.k+'-own-save')}>Save</button></div>`:''}
    <div class="fld-keys">
      <button class="trbtn" aria-pressed="${!!trOn}" ${A('trf',F.k)} ${T('review-field-'+F.k+'-translate')}>${trOn?'Hide':'Show'} translation</button>
      <button class="trbtn" ${A('both',i)} ${T('review-field-'+F.k+'-both')}>Keep two ${K('b')}</button>
      <button class="trbtn" ${A('own',i)} ${T('review-field-'+F.k+'-own')}>Type your own ${K('e')}</button>
      ${on?`<span>${K('1')}${K('2')}${K('3')} pick</span><span>${K('a')} accept and next</span>`:''}</div>
  </div>`;
}
function ledgerRow(r){
  const on = S.dFocus===r.k, empty = r.v===null, P = S.pick && S.pick.row===r.k ? S.pick : null;
  let inner = '';
  if(!empty && r.quotes){
    inner = `${r.quotes.map(q=>`<span class="fact quoted">“${esc(q.t)}” <span class="chip lang">${q.lang}</span></span>${S.ledTr[r.k]?`<span class="trp"><b>machine translation, may be wrong:</b> ${esc(q.tr)}</span>`:''}`).join('')}
      <div class="rec-note" ${T('descent-recorded-note')}>Recorded as written by the source (${r.quotes.map(q=>LANGN[q.lang]||q.lang).filter((x,i,a)=>a.indexOf(x)===i).join(', ')}). Not converted to numbers.</div>
      <div class="prov" style="margin-top:4px">${r.prov.map(p=>`<span class="src-tag">${p.l}</span>`).join('')}</div>
      <div class="muted small" style="margin-top:4px">recorded by ${r.by}</div>
      <div class="acts"><button class="trbtn" aria-pressed="${!!S.ledTr[r.k]}" ${A('ledTr',r.k)} ${T('descent-row-translate')}>${S.ledTr[r.k]?'Hide':'Show'} machine translation</button>${S.sessionRec[r.k]?`<button class="trbtn undo" ${A('dUndo',r.k)} ${T('descent-undo')}>Undo this fact ${K('u')}</button>`:''}</div>`;
  } else if(!empty){
    inner = `<span class="fact">${esc(r.v)}</span><div class="prov">${r.prov.map(p=>p.t==='src'?`<span class="src-tag">${p.l}</span>`:`<span class="cur-tag">${p.l}</span>`).join('')}</div>
      ${r.prov.filter(p=>p.q).map(p=>`<div class="q2">“${esc(p.q)}”</div>`).join('')}${r.prov.filter(p=>p.pic).map(p=>`<div class="q2">picture: ${esc(p.pic)}</div>`).join('')}${r.prov.filter(p=>p.note).map(p=>`<div class="c2">${esc(p.note)}</div>`).join('')}
      ${r.by?`<div class="muted small" style="margin-top:4px">recorded by ${r.by}</div>`:''}${S.sessionRec[r.k]?`<div class="acts"><button class="trbtn undo" ${A('dUndo',r.k)} ${T('descent-undo')}>Undo this fact ${K('u')}</button></div>`:''}`;
  } else if(P){
    const src = P.mode==='quote' ? `<div class="muted small">Click a statement in the evidence panel on the left. Its words are recorded as they are written.</div>`
      : P.mode==='picture' ? (P.sel!=null?`<div class="prov"><span class="src-tag">descent sketch · own</span></div><div class="q2">picture: ${DPIC[P.sel].d}</div>`:`<div class="muted small">Mark the picture in the evidence panel on the left.</div>`)
      : `<div class="prov"><span class="cur-tag">entered by Michel</span></div>`;
    const ready = (P.mode==='enter' ? true : P.mode==='picture' && P.sel!=null);
    inner = `<span class="fact">${P.mode==='enter'?'Entered by you':'Recording from a '+(P.mode==='quote'?'quote':'picture')}</span>${src}
      ${ready?`<div class="entry"><label for="dval">The fact, as ${P.mode==='enter'?'you know it':'the '+(P.mode==='quote'?'quote':'picture')+' states it'} (not prefilled)</label>
        <input id="dval" data-in="dval" value="${esc(S.draftVal)}" placeholder="Type the fact" ${T('descent-value')} autocomplete="off">
        ${P.mode==='enter'?`<label for="dnote">How do you know? (required)</label><textarea id="dnote" data-in="dnote" ${T('descent-note')} placeholder="e.g. own ascent, 2019">${esc(S.draftNote)}</textarea>`:''}</div>`:''}
      <div class="acts">${P.mode==='quote'?'':`<button class="btn small primary" ${A('dsave')} ${T('descent-save')} ${canSave()?'':'disabled'}>Save fact</button>`}<button class="btn small" ${A('dcancel')} ${T('descent-cancel')}>Cancel</button></div>`;
  } else {
    inner = `<span class="fact">${r.k==='anchors'?'No source gives these positions.':r.k==='bad'?'No source states this.':'Empty. No value is suggested.'}</span>
      ${on?`<div class="acts"><button class="btn small" ${A('dquote')} ${T('descent-use-quote')}>Use a quote ${K('q')}</button><button class="btn small" ${A('dpic')} ${T('descent-use-picture')}>Use a picture</button><button class="btn small" ${A('denter')} ${T('descent-enter')}>Enter as curator</button></div><div class="muted small" style="margin-top:6px">or leave it empty</div>`:''}`;
  }
  return `<div class="led ${on?'on':''} ${empty&&!P?'empty':''}" ${A('drow',r.k)} ${T('descent-row-'+r.k)} role="group" aria-label="${r.f}"><div class="f">${r.f}${empty&&!P?'<span class="chip" style="margin-left:auto">empty</span>':''}</div>${inner}</div>`;
}
function canSave(){
  const P = S.pick; if(!P) return false;
  if(P.mode==='enter') return S.draftVal.trim().length>0 && S.draftNote.trim().length>0;
  return P.sel!=null && S.draftVal.trim().length>0;
}
SCR.review = () => {
  const tab = S.evTab || evFor();
  const TL = {A:'guidebook A',B:'blog A',C:'database 1',S:'sketch'};
  const tabs = [['A',SRC.A],['B',SRC.B],['C',SRC.C],['S',SRC.S]].map(([id,s])=>`<button class="tab" aria-selected="${tab===id}" ${A('evtab',id)} ${T('evidence-tab-'+id)} title="${s.n}, ${s.kind}">${TL[id]}${id==='S'?'':` <span class="chip lang">${s.l}</span>`}</button>`).join('')+`<button class="tab" aria-selected="${tab==='map'}" ${A('evtab','map')} ${T('evidence-tab-map')}>Map</button>`;
  const evc = S.evCollapsed===null ? (S.dock==='right' && innerWidth < 1360) : S.evCollapsed;
  const collapsed = evc && !(S.pick && S.pick.mode!=='enter');
  const p1 = S.pick && S.pick.mode!=='enter'
    ? `<section class="pn ev">${pickPanel()}</section>`
    : collapsed
    ? `<section class="pn ev evc" aria-label="Evidence, collapsed"><button class="evc-btn" ${A('evCollapse')} ${T('evidence-expand')} aria-label="Show the evidence panel"><span>» Show evidence</span></button>${[['A','guidebook A'],['B','blog A'],['C','database 1'],['S','sketch'],['map','Map']].map(([id,n])=>`<button class="evc-tab ${tab===id?'on':''}" ${A('evtabOpen',id)} ${T('evidence-tab-'+id)}><span>${n}</span></button>`).join('')}</section>`
    : `<section class="pn ev"><div class="tabs"><button class="tab evc-close" ${A('evCollapse')} ${T('evidence-collapse')} title="Collapse the evidence panel to a tab strip" aria-label="Collapse evidence panel">«</button>${tabs}</div><div class="pn-b"><div class="ev-body">${evidence(tab)}</div></div></section>`;
  const open = openFields(), f = S.focus.field, fOn = i => S.zone==='fields' && f===i;
  const p2 = panel('dec',
    `<div class="row"><span class="eyebrow">Review · Cima Piccola · draft 1 of 3</span><span class="spacer"></span><button class="btn small ghost" ${A('draftNext')} ${T('review-draft-next')}>Next draft ›</button></div>
     <h1>Spigolo Giallo</h1>
     <div class="row wrap"><span class="lineage mono"><span>draft/cima-piccola/spigolo-giallo.json</span><span>normalise-2</span></span><span class="spacer"></span><button class="linkbtn" ${A('toRoster')} ${T('review-to-roster')}>Show on roster map ›</button></div>`,
    `<div class="sec"><div class="sec-h"><h2>Disagreements</h2><span class="n">${open} open of 3</span></div>${dispute(0)}${dispute(1)}${dispute(2)}</div>
     <div class="sec"><div class="fld ${fOn(3)?'on':''}"><button class="collapsed-row" ${A('agreed')} ${T('review-agreed-toggle')}><span><b>Agreed · 8 fields</b> <span class="muted">name, peak, first ascent, aspect, rock, gear, season, access</span></span><span class="muted">${S.agreedOpen?'▾':'▸'}</span></button>
       ${S.agreedOpen?`<div class="agreed-list"><div class="l">Name</div><div>Spigolo Giallo</div><div class="c">3 of 3</div><div class="l">Peak</div><div>Cima Piccola</div><div class="c">3 of 3</div><div class="l">First ascent</div><div>1933 · Comici, Varale, Zanutti</div><div class="c">2 of 2</div><div class="l">Aspect</div><div>South</div><div class="c">2 of 2</div><div class="l">Rock</div><div>Dolomite, yellow in the middle third</div><div class="c">2 of 2</div></div>`:''}</div></div>
     <div class="sec"><div class="sec-h"><h2>Pitches</h2><span class="n">12 · 13 counted · 14, by source</span></div>
       <div class="fld ${fOn(4)?'on':''}"><div class="pstrip">${Array.from({length:14},(_,i)=>{const c=i<5?'ok':i===5?'dis':i>11?'none':''; return `<button class="pcell ${c} ${S.pitchSel===i+1&&fOn(4)?'on':''}" ${A('pitch',i+1)} ${T('review-pitch-'+(i+1))} aria-label="Pitch ${i+1}"><b>${i+1}</b>${i===5?'VI':i>11?'?':''}</button>`}).join('')}</div>
         <h3>Pitch 6 · the crux</h3><div class="decided" style="margin-top:4px"><span class="val-pill">VI <small>per guidebook A</small></span><span class="val-pill" style="border-style:dashed">VI/VI+ <small>per local blog A</small></span><span class="val-pill">35 m <small>per guidebook A</small></span></div>
         <p class="quote" style="margin:6px 0 0">Traverse left to the edge, then straight up steeply. <span class="muted">Written fresh from guidebook A and local blog A.</span></p>
         <p class="muted small" style="margin:6px 0 0">Pitches 12–14 appear only in local blog A. The blog may split the last pitch in three.</p></div></div>
     <div class="sec"><div class="sec-h"><h2>Approach and parking</h2><span class="n">4 map features</span></div>
       <div class="fld ${fOn(5)?'on':''}"><button class="linkbtn" ${A('approach')} ${T('review-approach')}>Show approach on the map ${K('m')}</button>
         <ol class="steps"><li>Park at the Rifugio Auronzo car park (toll road). <span class="src-tag">database 1</span></li><li>Follow path 101 east to Rifugio Lavaredo, 25 min. <span class="src-tag">local blog A</span></li><li>Go up the scree to the start, right of the edge, 30 min. <span class="src-tag">guidebook A</span></li></ol>
         <div class="feat"><svg class="ico" viewBox="0 0 18 18"><rect x="4" y="4" width="10" height="10" transform="rotate(45 9 9)" fill="var(--src-line)"/></svg><span>Parking, 46.6136 N 12.3010 E</span><span class="src-tag">from source · database 1</span></div>
         <div class="feat"><svg class="ico" viewBox="0 0 18 18"><line x1="1" y1="9" x2="17" y2="9" stroke="var(--src-line)" stroke-width="3"/></svg><span>Path 101 to Rifugio Lavaredo</span><span class="src-tag">from source · OSM</span></div>
         <div class="feat"><svg class="ico" viewBox="0 0 18 18"><line x1="1" y1="9" x2="17" y2="9" stroke="var(--cur-line)" stroke-width="3" stroke-dasharray="4 2"/></svg><span>Scree line to the start</span><span class="cur-tag">placed by curator · Michel</span></div></div></div>`,
    open ? `<button class="btn" ${A('finish')} ${T('publish-open')}>Finish with ${open} open ${K('⇧↵')}</button><span class="small finish-note" ${T('finish-note')}><b>${open} disagreement${open===1?'':'s'} still open.</b> It cannot be published until ${open===1?'it is':'they are'} decided.</span>`
         : `<button class="btn primary" ${A('finish')} ${T('publish-open')}>Finish review ${K('⇧↵')}</button><span class="muted small">All disagreements decided · ${S.ledger.filter(r=>r.v===null).length} descent facts empty</span>`);
  const filled = S.ledger.filter(r=>r.v!==null), q = filled.filter(r=>r.prov.some(p=>p.t==='src')).length;
  const p3 = `<section class="pn ledger" ${T('descent-ledger')}>
    <div class="dl-head"><div class="t"><h2>Descent and abseils</h2><span class="ho">HUMAN ONLY</span></div>
      <div class="dl-rule"><b>Nothing here is prefilled, suggested or inferred.</b> Each fact quotes a source, points to a picture, or names the person who entered it. Agents cannot write here.</div></div>
    <div class="pn-b">${S.ledger.map(ledgerRow).join('')}</div>
    <div class="pn-f dl-foot">${q} quoted · ${filled.length-q} entered by people · ${S.ledger.length-filled.length} empty · <b>0 inferred</b></div></section>`;
  return {cols: collapsed ? '44px minmax(420px,1.3fr) minmax(320px,1fr)' : 'minmax(320px,1fr) minmax(360px,1.05fr) minmax(290px,.82fr)', html:p1+p2+p3};
};

/* ---------- publish ---------- */
function publishBlockers(id){
  const out = [], o = openFields();
  if(id==='sg' && o) out.push({text:`${o} disagreement${o===1?'':'s'} open`, html:`${o} disagreement${o===1?'':'s'} open <button class="linkbtn" ${A('go','review')} ${T('publish-back-review')}>decide in review ›</button>`});
  if(!S.pubCheck[id]) out.push({text:'descent sign-off not ticked', html:'descent sign-off not ticked (in the descent box above)'});
  return out;
}
function trailText(t){
  if(t==='@abseils'){ const r=S.ledger.find(x=>x.k==='abseils'); if(r.quotes) return `<b>“${esc(r.quotes[0].t)}”</b> <span class="chip lang">${r.quotes[0].lang}</span>, the source’s own words`; return r.v?`<b>${esc(r.v)}</b>`:'<span class="muted">Empty. Nobody has recorded it yet, so the record will say “not stated”.</span>'; }
  if(t==='@abseils-by'){ const r=S.ledger.find(x=>x.k==='abseils'); return r.v?`Recorded by Michel in the descent ledger, quoting the source`:'No decision yet: the descent ledger row is empty'; }
  if(t==='@length'){ const d=fieldDecided(0), F=FIELDS[0]; return d===null?'<span class="muted">Not decided yet</span>':d==='both'?`<b>${F.opts[0][1]}</b> per ${SRC[F.opts[0][0]].n} · <b>${F.opts[1][1]}</b> per ${SRC[F.opts[1][0]].n}`:d==='own'?`<b>${esc(S.own[0])}</b> entered by Michel`:`<b>${F.opts[d][1]}</b> per ${SRC[F.opts[d][0]].n}`; }
  if(t==='@length-by'){ const d=fieldDecided(0); return d===null?'Waiting in review':d==='both'?'Kept two values, Michel':'Picked by Michel'; }
  return t;
}
SCR.publish = () => {
  const id = S.pub, open = openFields(), isSG = id==='sg';
  const trails = TRAILS[id], T0 = trails[Math.min(S.trail, trails.length-1)];
  const p1 = panel('list', `<div class="eyebrow">Publish · ready routes</div><h1 class="sm">${readyRoutes()} ready</h1>`,
    `<div>
      <button class="lead ${id==='cr'?'on':''}" ${A('pub','cr')} ${T('publish-route-cr')}><span class="g" style="display:inline-grid">${glyph(S.published.cr?'done':'waiting')}</span><span><span class="nm" style="display:block">Cassin-Ratti v1</span><span class="dm" style="display:block">Cima Ovest · review finished by Dan</span></span><span class="chip">${S.published.cr?'published':'ready'}</span></button>
      <button class="lead ${id==='sg'?'on':''}" ${A('pub','sg')} ${T('publish-route-sg')}><span class="g" style="display:inline-grid">${glyph(S.published.sg?'done':S.reviewDone?'waiting':'need')}</span><span><span class="nm" style="display:block">Spigolo Giallo v3</span><span class="dm" style="display:block">Cima Piccola · ${S.reviewDone?'review finished by Michel':'review still open'}</span></span><span class="chip">${S.published.sg?'published':!S.reviewDone?'in review':openFields()?openFields()+' open · not ready':'ready'}</span></button>
    </div>`);
  const p2 = panel('ev', `<div class="eyebrow">Lineage · from the curated field back to the source</div><div class="samples" style="margin-top:8px">${trails.map((t,i)=>`<button class="btn small ${t===T0?'primary':''}" ${A('trail',i)} ${T('publish-trail-'+(i+1))}>${t.f}</button>`).join('')}</div>`,
    `<div class="ev-body"><div class="chain">${T0.chain.map(c=>`<div class="link ${c[1]}"><div class="stage">${c[0]}</div><div class="body">${trailText(c[2])}<div class="p mono">${c[3]}</div></div></div>`).join('')}</div></div>`);
  const CR_LEDGER = [
    {k:'method', f:'Method', v:'q', quotes:[{t:'Abstieg über den Normalweg', lang:'de', ref:'guidebook A · p.121'}], prov:[{t:'src', l:'guidebook A · p.121'}], by:'Dan · 30 Nov'},
    {k:'rope', f:'Rope needed', v:'No abseil, walk off', prov:[{t:'cur', l:'entered by Dan · 30 Nov'}]},
    {k:'anchors', f:'Abseil anchors', v:null}];
  const L = isSG ? S.ledger : CR_LEDGER;
  const empty = L.filter(r=>r.v===null);
  const checks = isSG ? [
    [open===0, open===0?'3 disagreements decided':`${open} of 3 disagreements still open`, open===0?'':'go back to review'],
    [true, 'Pictures in the record: 1 own · 4 stay private evidence', ''],
    [true, 'Text written fresh from the facts', 'no copied text'],
    [true, 'No one else saved this route since you opened it', '']
  ] : [
    [true,'2 disagreements decided by Dan',''],[true,'Pictures in the record: 2 own',''],[true,'Text written fresh from the facts','']
  ];
  const ok = checks.every(c=>c[0]) && S.pubCheck[id] && !S.published[id];
  const factHTML = r => r.v===null ? `<span class="unk">unknown to climbers</span>`
    : r.quotes ? r.quotes.map(q=>`<b>“${esc(q.t)}”</b> <span class="chip lang">${q.lang}</span>`).join('<br>') : `<b>${esc(r.v)}</b>`;
  const srcHTML = r => r.v===null ? '<span class="muted small">no source</span>' : r.prov.map(p=>p.t==='src'?`<span class="src-tag">${p.l}</span>`:`<span class="cur-tag">${p.l}</span>`).join(' ');
  const blockers = publishBlockers(id);
  const p3 = panel('dec', `<div class="eyebrow">Publish · ${isSG?'Cima Piccola':'Cima Ovest'}</div><div class="row"><h1 style="margin:0">${isSG?'Spigolo Giallo':'Cassin-Ratti'} ${isSG?'v3':'v1'}</h1><span class="muted small">${isSG?'replaces v2, published by Dan on 12 Nov':'first version'}</span></div>`,
    `<div class="pad">${S.published[id]?`<div class="done-banner">Published ${isSG?'v3':'v1'} by Michel · 2 Dec 2026</div>`:''}
      <div class="pubdesc" ${T('publish-descent')}>
        <div class="pubdesc-h"><h2>Descent, as it will be published</h2><span class="ho">HUMAN ONLY</span></div>
        <div class="pubdesc-list">${L.map(r=>`<div class="pdrow ${r.v===null?'empty':''}"><div class="f">${r.f}</div><div>${factHTML(r)}<div style="margin-top:3px">${srcHTML(r)}</div></div></div>`).join('')}</div>
        ${empty.length?`<div class="chk neutral" ${T('publish-descent-empty')}><span class="box w"></span><span>${empty.length} descent fact${empty.length>1?'s':''} empty: allowed, shown as unknown to climbers<span class="mono muted" style="display:block">${empty.map(r=>r.f.split(',')[0].toLowerCase()).join(' · ')}</span></span><span></span></div>`:''}
        <button class="chk signoff" ${A('pubchk')} ${T('publish-check-descent')} aria-pressed="${!!S.pubCheck[id]}"><span class="box ${S.pubCheck[id]?'y':''}"></span><b>I have read the descent section above and it is right.</b><span></span></button>
      </div>
      <h2 style="margin:16px 0 8px">Other checks</h2>
      <div class="checks" ${T('publish-checklist')}>${checks.map(c=>`<div class="chk ${c[0]?'':'bad'}"><span class="box ${c[0]?'y':'n'}"></span><span>${c[1]}</span><span class="mono muted">${c[2]}</span></div>`).join('')}</div>
      <div class="kv"><div class="l">Publishing as</div><div>Michel</div><div class="l">Writes to</div><div class="mono">record/italy/dolomites/${isSG?'cima-piccola/spigolo-giallo':'cima-ovest/cassin-ratti'}.json</div><div class="l">Built from</div><div>3 uncurated records, unchanged and kept</div></div></div>`,
    `<div class="pubfoot">${S.published[id]?'':blockers.length?`<ul class="blockers" ${T('publish-blockers')} aria-live="polite"><li class="bh">Not publishable yet:</li>${blockers.map(b=>`<li>${b.html}</li>`).join('')}</ul>`:`<div class="blockers ok" ${T('publish-blockers')}>Nothing blocks publishing.</div>`}
      <button class="btn primary" ${A('publish')} ${T('publish-confirm')} ${ok?'':'disabled'}>${S.published[id]?'Published':'Publish '+(isSG?'v3':'v1')} ${K('⇧↵')}</button></div>`);
  return {cols:'minmax(230px,270px) minmax(0,1fr) minmax(380px,460px)', html:p1+p2+p3};
};

/* ============================== RENDER ============================== */
const KEYS = {
  home:[['j k','move'],['↵','open'],['n','new research']],
  brief:[['↵','start research']],
  survey:[['j k','move'],['a','approve'],['p','park'],['x','reject'],['f','books to buy']],
  roster:[['j k','move'],['space','tick for search']],
  capture:[['1 2 3','sample'],['a','approve'],['x','send back']],
  extract:[['j k','move']],
  match:[['a','confirm'],['x','reject'],['j k','move']],
  normalise:[['j k','move']],
  review:[['1 2 3','pick'],['j k','field'],['d','descent'],['q','use a quote'],['b','keep two'],['e','own'],['m','map'],['⇧↵','finish']],
  publish:[['1 2 3','trail'],['⇧↵','publish']]
};
const GLOBAL_KEYS = [['u','undo'],['g 1–9','stage'],['i','inbox'],['\\','stage detail'],['[ ]','prev / next item'],['t','theme'],['?','all shortcuts']];
let shell, work, pl;
function build(){
  document.body.innerHTML = `<div class="shell" id="shell">
    <header class="hd">
      <div class="brand"><svg viewBox="0 0 22 22" aria-hidden="true"><rect x="1" y="3" width="9" height="16" fill="none" stroke="currentColor" stroke-width="1.6"/><rect x="3" y="8" width="5" height="3" fill="var(--src-line)"/><path d="M13 7h8M13 11h8M13 15h5" stroke="currentColor" stroke-width="1.6"/></svg><b>Research desk</b><span class="sr">Research desk</span></div>
      <div class="research"><span class="name">Tre Cime di Lavaredo</span><span class="id mono">${RID}</span></div>
      <div id="backchip"></div>
      <span class="spacer"></span>
      <div class="ctls" role="group" aria-label="Pipeline">
        <button class="ctl" ${A('dock')} ${T('pipeline-dock')} id="ctlDock"></button>
        <button class="ctl" ${A('detail')} ${T('pipeline-detail')} id="ctlDetail"></button>
        <button class="ctl" ${A('width')} ${T('pipeline-width')} id="ctlWidth" hidden></button>
        <button class="ctl" ${A('legend')} ${T('pipeline-legend')} id="ctlLegend" aria-expanded="false" aria-controls="legendPop">Legend</button>
      </div>
      <div class="theme" role="group" aria-label="Theme"><button ${A('theme','system')} ${T('theme-auto')}>Auto</button><button ${A('theme','light')} ${T('theme-light')}>Light</button><button ${A('theme','dark')} ${T('theme-dark')}>Dark</button></div>
      <div class="people"><span class="av me" title="Michel (you)">MU</span><span class="av" title="Dan">DK</span></div>
    </header>
    <nav class="pl" id="pl" aria-label="Pipeline"></nav>
    <main class="work" id="work" ${T('work')}></main>
    <footer class="ft"><div class="keys" id="keys"></div><button class="ctl small" ${A('keysPop')} ${T('shortcuts-open')} aria-expanded="false" aria-controls="keysPop">? All shortcuts</button>
      <div class="status" id="status" role="status" aria-live="polite" ${T('status')}></div><span class="sample">SAMPLE DATA · PROTOTYPE</span></footer>
  </div>
  <div class="pop" id="legendPop" ${T('legend-popover')} role="dialog" aria-label="Pipeline legend" hidden><div class="pop-h"><b>Pipeline legend</b><button class="ctl small" ${A('legend')} ${T('legend-close')}>Close</button></div><div class="pop-legend">${LEGEND_HTML}</div>
    <p class="muted small">A stage that needs a person always shows a diamond and its open count; its words (“10 to decide”) show when there is room, on hover or focus, and to screen readers.</p></div>
  <div class="pop" id="keysPop" ${T('shortcuts-popover')} role="dialog" aria-label="All shortcuts" hidden></div>
`;
  shell = $('#shell'); work = $('#work'); pl = $('#pl');
}
let lastScreen = null;
function fitKeys(){
  const box = $('#keys'); const items = Array.from(box.children);
  items.forEach(e=>e.hidden=false);
  for(let i=items.length-1; i>=0 && box.scrollWidth > box.clientWidth + 1; i--) items[i].hidden = true;
}
function render(){
  const mode = plMode();
  shell.className = 'shell pl-'+mode;
  document.body.dataset.pipeline = mode;
  document.body.dataset.dock = S.dock;
  document.body.dataset.screen = S.screen;
  document.body.dataset.variant = V.id;
  pl.innerHTML = pipelineHTML(mode);
  const same = lastScreen === S.screen;
  const scrolls = same ? Array.from(work.querySelectorAll('.pn-b')).map(e=>e.scrollTop) : [];
  const scr = SCR[S.screen]();
  work.style.setProperty('--cols', scr.cols);
  work.innerHTML = scr.html;
  if(same) work.querySelectorAll('.pn-b').forEach((e,i)=>{ if(scrolls[i]!=null) e.scrollTop = scrolls[i]; });
  else work.querySelectorAll('.pn-b').forEach(e=>e.scrollTop=0);
  lastScreen = S.screen;
  $('#backchip').innerHTML = S.back && S.screen!=='review' ? `<button class="backchip" ${A('back')} ${T('nav-back')} title="Return to the draft you were reviewing, decisions kept">← ${esc(S.back.label)}</button>` : '';
  $('#ctlDock').textContent = S.dock==='right' ? 'Dock top' : 'Dock right';
  $('#ctlDock').setAttribute('aria-label', S.dock==='right' ? 'Dock the pipeline across the top' : 'Dock the pipeline on the right');
  $('#ctlDetail').textContent = detailOn() ? 'Hide stage detail' : 'Show stage detail';
  $('#ctlDetail').setAttribute('aria-pressed', detailOn());
  $('#ctlWidth').hidden = S.dock!=='right'; $('#ctlWidth').textContent = S.wideRight ? 'Narrow bar' : 'Wide bar';
  pl.classList.toggle('detail', S.detail);
  $('#ctlLegend').setAttribute('aria-expanded', S.legendOpen);
  $('#legendPop').hidden = !S.legendOpen;
  const all = S.pick && S.pick.mode==='quote' ? [['↑ ↓','statement'],['↵','record'],['esc','cancel'],...GLOBAL_KEYS] : [...(KEYS[S.screen]||[]), ...GLOBAL_KEYS];
  $('#keys').innerHTML = all.map(([k,l])=>`<span>${k.split(' ').map(K).join('')} ${l}</span>`).join('');
  $('#keysPop').hidden = !S.keysOpen;
  $('#keysPop').innerHTML = `<div class="pop-h"><b>Shortcuts</b><button class="ctl small" ${A('keysPop')} ${T('shortcuts-close')}>Close</button></div><div class="pop-keys">${all.map(([k,l])=>`<span>${k.split(' ').map(K).join('')}</span><span>${l}</span>`).join('')}</div>`;
  $$('.theme button').forEach(b=>b.setAttribute('aria-pressed', b.dataset.v===S.theme));
  fitPipeline(); fitKeys();
  if(S.focusNext){ const fe = document.querySelector(S.focusNext); if(fe) fe.focus(); S.focusNext = null; }
  if(S._scrollOn){ const on = work.querySelector('.lead.on,.mg.on,tr.on,.led.on,.fld.on,.ibr.on'); if(on) on.scrollIntoView({block:'nearest'}); S._scrollOn=false; }
}
function setTheme(t){ S.theme=t; if(t==='system') document.documentElement.removeAttribute('data-theme'); else document.documentElement.setAttribute('data-theme',t); render(); }
/* Leaving a draft for any other screen keeps a way back to it, with its decisions. */
function go(sc){
  if(S.screen==='review' && sc!=='review') S.back = {screen:'review', zone:S.zone, label:'Back to review · Spigolo Giallo'};
  if(sc==='review'){ S.back = null; S.reviewSeen = true; }
  S.screen = sc; S.evTab = null; render();
}
addEventListener('resize', () => { fitPipeline(); fitKeys(); });
if(document.fonts && document.fonts.ready) document.fonts.ready.then(() => { fitPipeline(); fitKeys(); });
/* stage state lines are in title and aria-label; no floating tooltip covers the page */

/* ============================== ACTIONS ============================== */
function nextVisibleLead(from){
  for(let i=from+1;i<FLAT.length;i++) if(leadVisible(FLAT[i],i)) return i;
  return from;
}
function openInboxItem(id){
  const it = INBOX.find(x=>x.id===id); if(!it) return;
  S.focus.inbox = INBOX.indexOf(it);
  if(it.cap) S.cap = it.cap;
  if(it.pub) S.pub = it.pub;
  if(id==='survey'){ S.leadFilter='all'; S.focus.lead = FLAT.findIndex((l,i)=>leadSt(i)==='found'); if(S.focus.lead<0) S.focus.lead=0; }
  if(id==='review'){ S.zone='fields'; }
  go(it.screen);
}
function act(a, v, el){
  const f = S.focus;
  switch(a){
    case 'home': go('home'); break;
    case 'stage': if(v==='publish') S.pub = S.reviewSeen ? 'sg' : 'cr'; go(v); break;
    case 'inbox': openInboxItem(v); break;
    case 'go': go(v); break;
    case 'detail': S.detail=!S.detail; savePrefs(); render(); break;
    case 'width': S.wideRight=!S.wideRight; savePrefs(); render(); break;
    case 'dock': S.dock = S.dock==='right' ? 'top' : 'right'; savePrefs(); render(); toast('Pipeline docked '+(S.dock==='right'?'on the right':'across the top')+'. This browser remembers it.'); break;
    case 'legend': S.legendOpen=!S.legendOpen; S.keysOpen=false; render(); break;
    case 'keysPop': S.keysOpen=!S.keysOpen; S.legendOpen=false; render(); break;
    case 'shop': toast('Sample link: '+v+' (not a real shop)'); break;
    case 'evCollapse': { const cur = S.evCollapsed===null ? (S.dock==='right' && innerWidth < 1360) : S.evCollapsed; S.evCollapsed=!cur; render(); break; }
    case 'evtabOpen': S.evTab=v; S.evCollapsed=false; render(); break;
    case 'theme': setTheme(v); break;
    case 'back': { const b=S.back; if(b){ S.zone=b.zone||S.zone; go(b.screen); } break; }
    case 'research': if(v!=='tre-cime') toast('Only Tre Cime di Lavaredo is drawn in this prototype'); break;
    /* brief */
    case 'found': S.foundSel=+v; render(); break;
    case 'lang': S.langs[v]=!S.langs[v]; render(); break;
    case 'start': toast('Research opened · '+RID); go('survey'); break;
    /* survey */
    case 'lead': f.lead=+v; S.booksOverview=false; render(); break;
    case 'leadFilter': S.leadFilter=v; S.booksOverview=(v==='books'); if(v!=='books'&&!leadVisible(FLAT[f.lead],f.lead)){ const n=FLAT.findIndex((l,i)=>leadVisible(l,i)); if(n>=0) f.lead=n; } render(); break;
    case 'leadAct': { S.leadState[f.lead]=v; toast(FLAT[f.lead].n+': '+v); f.lead=nextVisibleLead(f.lead); if(FLAT.every((l,i)=>leadSt(i)!=='found')) S.done.survey=1; render(); break; }
    case 'leadAdd': { const inp=work.querySelector('[data-test=lead-add-input]'); toast((inp&&inp.value.trim()?'Added: '+inp.value.trim():'Paste a link first')+' (sample)'); break; }
    /* roster */
    case 'route': f.route=+v; render(); break;
    case 'rfilter': S.rfilter[v]=!S.rfilter[v]; render(); break;
    case 'rtick': S.rtick[v]=!S.rtick[v]; render(); break;
    case 'openDraft': go('review'); break;
    case 'toQueue': S.cap='queue'; go('capture'); break;
    /* capture */
    case 'cap': S.cap=v; render(); break;
    case 'sample': S.sample=+v; render(); break;
    case 'recipeOk': S.recipeOk=true; S.done.recipe=1; toast('Recipe approved · 61 pages queued'); render(); break;
    case 'recipeBack': toast('Sent back to the recipe agent with a note'); break;
    case 'queueStart': S.queueOn=true; S.done.queue=1; toast('Queue started · capture-3'); render(); break;
    /* extract, normalise */
    case 'extract': f.extract=+v; render(); break;
    case 'norm': f.norm=+v; render(); break;
    case 'normTr': S.normTr=!S.normTr; render(); break;
    /* match */
    case 'grp': f.match=+v; render(); break;
    case 'grpOk': case 'grpNo': case 'grpMap': {
      S.groupState[f.match] = a==='grpOk'?'ok':a==='grpNo'?'no':'mapped';
      toast(GROUPS[f.match].name.replace(' ?','')+(a==='grpOk'?': confirmed. Undo or go to the next group.':a==='grpNo'?': rejected. Undo or go to the next group.':': mapping saved. Undo or go to the next group.'));
      /* stay on the decided group, with Undo and a deliberate "Next group" */
      const gi = f.match; pushUndo(GROUPS[gi].name.replace(' ?','')+' decision', () => { delete S.groupState[gi]; f.match = gi; });
      S.focusNext = '#matchNext';
      render(); break; }
    case 'grpUndo': { const gi=+v; delete S.groupState[gi]; S.undo = S.undo.filter(u=>u.label!==GROUPS[gi].name.replace(' ?','')+' decision'); toast(GROUPS[gi].name.replace(' ?','')+': back to waiting'); render(); break; }
    case 'grpNext': { const nx = GROUPS.findIndex((g,i)=>i>f.match && !S.groupState[i]); f.match = nx>=0 ? nx : Math.min(GROUPS.length-1,f.match+1); render(); break; }
    /* review */
    case 'fld': S.zone='fields'; f.field=+v; S.evTab=null; render(); break;
    case 'pick': { const [i,j]=v.split(':').map(Number); const prev=S.field[i]; pushUndo(FIELDS[i].name+' pick', () => { if(prev===undefined) delete S.field[i]; else S.field[i]=prev; }); S.zone='fields'; f.field=i; S.field[i]=j; S.evTab=null; toast(`${FIELDS[i].name}: ${FIELDS[i].opts[j][1]} per ${SRC[FIELDS[i].opts[j][0]].n}`); render(); break; }
    case 'both': { const i=+v; const prev=S.field[i]; pushUndo(FIELDS[i].name+' pick', () => { if(prev===undefined) delete S.field[i]; else S.field[i]=prev; }); S.zone='fields'; f.field=i; S.field[i]='both'; toast(FIELDS[i].name+': two attributed values kept'); render(); break; }
    case 'own': S.zone='fields'; f.field=+v; S.ownOpen=+v; render(); setTimeout(()=>{const e=work.querySelector('[data-in=own]'); if(e) e.focus();},0); break;
    case 'ownSave': { const i=+v, e=work.querySelector('[data-in=own]'); if(e&&e.value.trim()){ S.own[i]=e.value.trim(); S.field[i]='own'; S.ownOpen=null; toast(FIELDS[i].name+': own value saved as entered by curator'); render(); } break; }
    case 'trf': S.trOpen[v]=!S.trOpen[v]; render(); break;
    case 'fldUndo': { const i=+v; delete S.field[i]; S.undo = S.undo.filter(u=>u.label!==FIELDS[i].name+' pick'); toast(FIELDS[i].name+': back to undecided'); render(); break; }
    case 'undoLast': { const u = S.undo.pop(); if(!u){ toast('Nothing to undo'); break; } u.fn(); toast('Undone: '+u.label); render(); break; }
    case 'agreed': S.zone='fields'; f.field=3; S.agreedOpen=!S.agreedOpen; render(); break;
    case 'pitch': S.zone='fields'; f.field=4; S.pitchSel=+v; S.evTab='A'; render(); break;
    case 'approach': S.zone='fields'; f.field=5; S.evTab='map'; render(); break;
    case 'evtab': S.evTab=v; render(); break;
    case 'evTr': S.evTr=!S.evTr; render(); break;
    case 'toRoster': f.route=0; go('roster'); break;
    case 'draftNext': toast('Only Spigolo Giallo is drawn in this prototype'); break;
    case 'finish': { const o=openFields(); S.reviewDone=true; S.pub='sg'; go('publish'); S.back=null; render(); toast(o?`Spigolo Giallo moved to Publish but not ready: ${o} disagreement${o===1?'':'s'} open.`:'Review finished. Spigolo Giallo is ready to publish.'); break; }
    case 'drow': if(S.dFocus!==v || S.zone!=='descent'){ if(S.pick && S.pick.row!==v) S.pick=null; S.dFocus=v; S.zone='descent'; S.evTab=null; render(); } break;
    case 'dquote': S.pick={row:S.dFocus, mode:'quote', sel:null}; S.zone='descent'; S.draftVal=''; S.focusNext='.qlines'; render(); break;
    case 'dpic': S.pick={row:S.dFocus, mode:'picture', sel:null}; S.zone='descent'; S.draftVal=''; render(); break;
    case 'denter': S.pick={row:S.dFocus, mode:'enter', sel:null}; S.zone='descent'; S.draftVal=''; S.draftNote=''; render(); setTimeout(()=>{const e=$('#dval'); if(e) e.focus();},0); break;
    case 'dq': { /* the source's own words become the fact: nothing paraphrased, converted or summarised */
      const q = DQ[+v], row = S.ledger.find(r=>r.k===S.pick.row);
      row.v = 'q'; row.quotes = [{t:q.t, lang:SRC[q.s].l, ref:q.ref, tr:q.tr}];
      row.prov = [{t:'src', l:q.ref}]; row.by = 'Michel · 2 Dec';
      S.pick = null; S.evTab = q.s; S.evCollapsed = false; S.justRecorded = row.k; S.sessionRec[row.k] = true; /* keep the source text in view */
      pushUndo(row.f+' quote', () => { row.v=null; row.prov=null; row.by=null; row.quotes=null; delete S.sessionRec[row.k]; S.dFocus=row.k; });
      S.focusNext = `[data-test=descent-undo][data-v=${row.k}]`;
      toast(`${row.f.split(',')[0]}: recorded as written by ${q.ref.split(' · ')[0]}. Undo is on the row.`); render(); break; }
    case 'dUndo': { const row = S.ledger.find(r=>r.k===v); const tab = S.evTab || evFor(); row.v=null; row.prov=null; row.by=null; row.quotes=null; S.justRecorded=null; delete S.sessionRec[v]; S.undo = S.undo.filter(u=>u.label!==row.f+' quote' && u.label!==row.f+' entry'); S.dFocus=v; S.evTab=tab; toast(row.f+': back to empty'); render(); break; }
    case 'dShowMap': S.evTab='map'; S.evCollapsed=false; render(); break;
    case 'ledTr': S.ledTr[v]=!S.ledTr[v]; render(); break;
    case 'dp': S.pick.sel=+v; render(); setTimeout(()=>{const e=$('#dval'); if(e) e.focus();},0); break;
    case 'dcancel': { const was=S.pick; S.pick=null; S.draftVal=''; S.draftNote=''; if(was) S.focusNext='[data-test=descent-use-quote]'; render(); if(was) toast('Cancelled. Nothing was recorded.'); break; }
    case 'dsave': {
      if(!canSave()) return;
      const P=S.pick, row=S.ledger.find(r=>r.k===P.row);
      row.v=S.draftVal.trim();
      row.prov = P.mode==='quote' ? [{t:'src', l:DQ[P.sel].ref, q:DQ[P.sel].t}] : P.mode==='picture' ? [{t:'src', l:'descent sketch · Dan · own', pic:DPIC[P.sel].d}] : [{t:'cur', l:'entered by Michel · 2 Dec', note:'Michel: '+S.draftNote.trim()}];
      row.by='Michel · 2 Dec'; row.quotes=null;
      const keepTab = P.mode==='picture' ? 'S' : (S.evTab || evFor());
      S.pick=null; S.draftVal=''; S.draftNote=''; S.evTab=keepTab; S.justRecorded=row.k; S.sessionRec[row.k]=true;
      pushUndo(row.f+' entry', () => { row.v=null; row.prov=null; row.by=null; delete S.sessionRec[row.k]; S.dFocus=row.k; });
      toast(row.f+': recorded with its '+(P.mode==='enter'?'curator note':P.mode)); render(); break; }
    /* publish */
    case 'pub': S.pub=v; S.trail=0; render(); break;
    case 'trail': S.trail=+v; render(); break;
    case 'pubchk': S.pubCheck[S.pub]=!S.pubCheck[S.pub]; render(); break;
    case 'publish': S.published[S.pub]=true; if(S.pub==='cr') S.done.publish=1; toast('Published '+(S.pub==='sg'?'Spigolo Giallo v3':'Cassin-Ratti v1')); render(); break;
  }
}
document.addEventListener('click', e => {
  if(e.target.closest('input,textarea,select')) return;
  const t = e.target.closest('[data-a]'); if(!t) return;
  if(t.disabled) return;
  e.preventDefault();
  act(t.dataset.a, t.dataset.v, t);
});
document.addEventListener('input', e => {
  const k = e.target.dataset.in; if(!k) return;
  if(k==='radius'){ S.radius=+e.target.value; $('#rv').textContent=S.radius+' km'; const m=$('#briefmap .map'); if(m) m.outerHTML=mapSVG({radius:S.radius}); const bn=$('#boxnote'); if(bn) bn.textContent=`Box for scrapers: ${(S.radius*2).toFixed(0)} × ${(S.radius*2).toFixed(0)} km, results trimmed to the circle`; pl.innerHTML=pipelineHTML(plMode()); fitPipeline(); }
  if(k==='place'){ S.place=e.target.value; const q=e.target.value.trim(); $('#found').innerHTML = q.length<2 ? '<button><span class="muted">Type at least two letters</span></button>' : `<button class="on" ${A('found',0)} ${T('brief-found-1')}><span>${esc(q)} <span class="muted">· best match: Tre Cime di Lavaredo, Italy</span></span><span class="mono muted">peak group</span></button>`; }
  if(k==='dval'){ S.draftVal=e.target.value; const b=work.querySelector('[data-test=descent-save]'); if(b) b.disabled=!canSave(); }
  if(k==='dnote'){ S.draftNote=e.target.value; const b=work.querySelector('[data-test=descent-save]'); if(b) b.disabled=!canSave(); }
});
document.addEventListener('change', e => {
  if(e.target.dataset.in==='map'){ const f=S.focus.match; S.mapping[f]=S.mapping[f]||{}; S.mapping[f][+e.target.dataset.j]=+e.target.value; }
});
/* hover linking (from option B): a row and its map pin light together */
document.addEventListener('mouseover', e => {
  const t = e.target.closest('[data-link]');
  $$('.lit').forEach(n=>n.classList.remove('lit'));
  if(!t) return;
  $$(`[data-link="${t.dataset.link}"]`).forEach(n=>n.classList.add('lit'));
});

/* ============================== KEYS ============================== */
const ORDER = INBOX.map(i=>i.id);
let gPending = false;
document.addEventListener('keydown', e => {
  if(e.target.matches && e.target.matches('input,select,textarea')){
    if(e.key==='Enter' && e.target.id==='dval' && canSave()){ e.preventDefault(); act('dsave'); }
    if(e.key==='Escape'){ e.target.blur(); }
    return;
  }
  if(e.metaKey||e.ctrlKey||e.altKey) return;
  const sc = S.screen, f = S.focus, k = e.key;
  if(gPending){ gPending=false; const n=+k; if(n>=1&&n<=9){ act('stage', stagesData()[n-1].id); return; } }
  if(k==='g'){ gPending=true; setTimeout(()=>gPending=false, 1200); return; }
  const mv = (key,n) => { f[key]=Math.max(0,Math.min(n-1,f[key]+(k==='j'?1:-1))); S.evTab=null; S._scrollOn=true; render(); };
  if(k==='t') return setTheme(S.theme==='system'?'light':S.theme==='light'?'dark':'system');
  if(k==='i') return act('home');
  if(k==='\\') return act('detail');
  if(k==='?') return act('keysPop');
  if(k==='u') return act('undoLast');
  if(S.pick && S.pick.mode==='quote' && (k==='ArrowDown'||k==='ArrowUp')){ e.preventDefault(); const qs=$$('.qline'); const i=qs.indexOf(document.activeElement); const n=qs[Math.max(0,Math.min(qs.length-1,(i<0?-1:i)+(k==='ArrowDown'?1:-1)))]; if(n) n.focus(); return; }
  if(k==='Escape' && (S.legendOpen||S.keysOpen)){ S.legendOpen=false; S.keysOpen=false; return render(); }
  if(k==='Escape' && S.pick) return act('dcancel');
  if(k===']'||k==='['){ const cur = sc==='home' ? -1 : (INBOX[f.inbox] && INBOX[f.inbox].screen===sc ? f.inbox : INBOX.findIndex(x=>x.screen===sc)); const n = cur<0 ? (k===']'?0:INBOX.length-1) : cur+(k===']'?1:-1); if(n>=0&&n<INBOX.length) openInboxItem(ORDER[n]); return; }
  if(sc==='home'){ if(k==='j'||k==='k') return mv('inbox',INBOX.length); if(k==='Enter') return openInboxItem(INBOX[f.inbox].id); if(k==='n') return go('brief'); }
  if(sc==='brief' && k==='Enter') return act('start');
  if(sc==='survey'){
    if(k==='j'||k==='k'){ const vis=FLAT.map((l,i)=>i).filter(i=>leadVisible(FLAT[i],i)); const p=vis.indexOf(f.lead); const n=vis[Math.max(0,Math.min(vis.length-1,(p<0?0:p)+(k==='j'?1:-1)))]; if(n!=null){ f.lead=n; S.booksOverview=false; S._scrollOn=true; render(); } return; }
    if(k==='a') act('leadAct','approved'); if(k==='p') act('leadAct','parked'); if(k==='x') act('leadAct','rejected'); if(k==='f') act('leadFilter','books');
  }
  if(sc==='roster'){ if(k==='j'||k==='k') return mv('route',ROUTES.length); if(k===' '){ e.preventDefault(); if(!ROUTES[f.route].mp) act('rtick',f.route); } }
  if(sc==='capture'){ if('123'.includes(k)&&S.cap==='recipe'){ act('sample',+k-1); } if(k==='a') act(S.cap==='queue'?'queueStart':'recipeOk'); if(k==='x'&&S.cap==='recipe') act('recipeBack'); }
  if(sc==='extract'&&(k==='j'||k==='k')) return mv('extract',RECORDS.length);
  if(sc==='normalise'&&(k==='j'||k==='k')) return mv('norm',DRAFTS.length);
  if(sc==='match'){ if(k==='j'||k==='k') return mv('match',GROUPS.length); if(k==='a') act(GROUPS[f.match].manual?'grpMap':'grpOk'); if(k==='x') act('grpNo'); }
  if(sc==='review'){
    if(k==='d'){ const nx=S.ledger.find(r=>r.v===null); return act('drow', nx?nx.k:'method'); }
    if(S.zone==='descent'){
      const keys=S.ledger.map(r=>r.k), p=keys.indexOf(S.dFocus);
      if(k==='j'||k==='k'){ S.pick=null; S.dFocus=keys[Math.max(0,Math.min(keys.length-1,p+(k==='j'?1:-1)))]; S.evTab=null; S._scrollOn=true; return render(); }
      const row=S.ledger[p];
      if(k==='q'&&row.v===null) return act('dquote');
      if(k==='m'){ S.evTab='map'; return render(); }
      if(k==='Enter'&&e.shiftKey) return act('finish');
      return;
    }
    if(k==='j'||k==='k') return mv('field',FIELDS.length);
    const i=f.field;
    if('123'.includes(k)&&FIELDS[i].opts) act('pick', i+':'+(+k-1));
    if(k==='b'&&FIELDS[i].opts) act('both', i);
    if(k==='e'&&FIELDS[i].opts){ e.preventDefault(); act('own', i); }
    if(k==='a'){ if(FIELDS[i].opts&&fieldDecided(i)===null) S.field[i]=0; f.field=Math.min(i+1,FIELDS.length-1); S.evTab=null; toast('Accepted'); render(); }
    if(k==='m'){ S.evTab='map'; render(); }
    if(k==='Enter'&&e.shiftKey) act('finish');
  }
  if(sc==='publish'){ if('123'.includes(k)) act('trail', +k-1);
    if(k==='Enter'&&e.shiftKey){ if(S.published[S.pub]) return; const bl = publishBlockers(S.pub); if(bl.length) toast('Not published: '+bl.map(b=>b.text).join('; ')+'.'); else act('publish'); } }
});

/* ============================== BOOT ============================== */
/* deep link for screenshots and testing: #screen=review&theme=dark&dock=top|right&pl=min|max&focus=descent&filter=books&pick=quote&ev=collapsed */
build();
(function(){
  const h = new URLSearchParams(location.hash.slice(1));
  const sc = h.get('screen'); if(sc && SCR[sc]) S.screen = sc;
  const th = h.get('theme'); if(th){ S.theme=th; if(th!=='system') document.documentElement.setAttribute('data-theme', th); }
  loadPrefs();
  if(h.get('dock')==='right'||h.get('dock')==='top') S.dock = h.get('dock');
  const p = h.get('pl');
  if(p==='min'||p==='max'){ S.detail = p==='max'; if(S.dock==='right') S.wideRight = p==='max'; }
  if(h.get('bar')) S.wideRight = h.get('bar')==='wide';
  if(h.get('reviewSeen')) S.reviewSeen = true;
  if(h.get('focus')==='descent'){ S.zone='descent'; S.dFocus='abseils'; }
  if(h.get('pick')) S.pick = {row:'abseils', mode:h.get('pick'), sel:h.get('sel')!=null?+h.get('sel'):null};
  if(h.get('filter')){ S.leadFilter=h.get('filter'); S.booksOverview = S.leadFilter==='books'; }
  if(h.get('cap')) S.cap=h.get('cap');
  if(h.get('pub')) S.pub=h.get('pub');
  if(h.get('reviewDone')) S.reviewDone=true;
  if(h.get('group')) S.focus.match=+h.get('group');
  if(h.get('ev')==='collapsed') S.evCollapsed=true;
  if(h.get('recorded')){ act('dquote'); act('dq', h.get('recorded')); return; }
  render();
})();
window.__D = {S, render, act, variant:V.id};
})();
