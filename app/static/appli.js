// Carte, tris et fiches (repris de la maquette). La gestion de la cave est dans la seconde moitié.
// Les vins viennent du serveur (/api/cave) ; carte.json contient le fond de carte déjà projeté.
const $=i=>document.getElementById(i),esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';')
const TYPES={rouge:['Rouge','#a3143a'],blanc:['Blanc','#e3bd45'],rose:['Rosé','#f58f97'],champagne:['Champagne','#8a6a2f'],petillant:['Pétillant','#e8762c'],'hors-vin':['Hors vin','#75808a']}
let URG={}
const OU=[1,2,3,4,5,0]
const TRIS={annee:'Année',urgence:'Urgence',type:'Type',region:'Région'}
let vins=[],tous=[],lieux={},ref={appellations:{},regions:{}},vue=null,cible,anim,suite=[],pos=0
const defaut={tri:'urgence',inv:false,types:[],urg:[],region:null,lieu:null,q:''}
let e={...defaut}
const nbt=n=>n+(n>1?' bouteilles':' bouteille'),som=a=>a.reduce((s,v)=>s+v.quantite,0)
const net=s=>s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/’/g,"'")
const an=v=>v.note_millesime&&v.millesime?v.millesime+' ?':v.millesime||'Sans millésime'
const ty=v=>TYPES[v.type][0]+(v.style?' '+v.style:'')
const merc=l=>Math.log(Math.tan(Math.PI/4+l*Math.PI/360))
const xy=(lon,lat)=>[(lon+5.6)*60,(merc(51.6)-merc(lat))*10800/Math.PI]
const passe=(v,sauf)=>(sauf=='type'||!e.types.length||e.types.includes(v.type))&&(sauf=='urg'||!e.urg.length||e.urg.includes(v.urgence))&&(sauf=='geo'||(!e.region||lieux[v.l].region==e.region)&&(!e.lieu||v.l==e.lieu))&&net(e.q).split(/\s+/).every(m=>v.txt.includes(m))

function donut(l,r){const t=som(l),c=2*Math.PI*(r-4);let o=0
 return `<svg width="${2*r}" height="${2*r}" aria-hidden="true"><circle cx="${r}" cy="${r}" r="${r}" fill="#fff"/>`+Object.keys(TYPES).map(k=>{const n=som(l.filter(v=>v.type==k))/t*c,s=n?`<circle cx="${r}" cy="${r}" r="${r-4}" fill="none" stroke="${TYPES[k][1]}" stroke-width="6" stroke-dasharray="${n} ${c-n}" stroke-dashoffset="${-o}" transform="rotate(-90 ${r} ${r})"/>`:'';o+=n;return s}).join('')+`<text x="${r}" y="${r}">${t}</text></svg>`}

function cadre(){const W=$('carte').clientWidth,H=$('carte').clientHeight;let a,b,c,d,m=[14,14,14,14]
 if(e.region){const p=Object.values(lieux).filter(l=>l.region==e.region&&l.lon!=null).map(l=>xy(l.lon,l.lat));a=Math.min(...p.map(q=>q[0]));c=Math.max(...p.map(q=>q[0]));b=Math.min(...p.map(q=>q[1]));d=Math.max(...p.map(q=>q[1]));m=[64,70,50,70]
  const s=e.region=='Corse'?30:26,x=(a+c)/2,y=(b+d)/2;if(c-a<s){a=x-s/2;c=x+s/2}if(d-b<s){b=y-s/2;d=y+s/2}}
 else{a=24;b=36;c=950;d=912}
 const k=Math.min((W-m[1]-m[3])/(c-a),(H-m[0]-m[2])/(d-b))
 return{k,x:(a+c)/2-(W/2+(m[3]-m[1])/2)/k,y:(b+d)/2-(H/2+(m[0]-m[2])/2)/k}}
function pose(v){vue=v;const W=$('carte').clientWidth,H=$('carte').clientHeight;$('fond').setAttribute('viewBox',[v.x,v.y,W/v.k,H/v.k].join(' '))}
function bouge(){cible=cadre();cancelAnimationFrame(anim)
 if(!vue||matchMedia('(prefers-reduced-motion:reduce)').matches||Math.abs(vue.k-cible.k)<1e-6){pose(cible);epingles();return}
 $('pins').innerHTML='';$('traits').innerHTML=''
 const W=$('carte').clientWidth/2,H=$('carte').clientHeight/2,d=vue,t0=performance.now(),cd=[d.x+W/d.k,d.y+H/d.k],cf=[cible.x+W/cible.k,cible.y+H/cible.k]
 const pas=t=>{let p=Math.min(1,Math.max(0,(t-t0)/480));if(p==1){pose(cible);epingles();return}p=1-(1-p)**3
  const k=d.k*(cible.k/d.k)**p,f=(1/d.k-1/k)/(1/d.k-1/cible.k),x=cd[0]+(cf[0]-cd[0])*f,y=cd[1]+(cf[1]-cd[1])*f;pose({k,x:x-W/k,y:y-H/k});anim=requestAnimationFrame(pas)}
 anim=requestAnimationFrame(pas)}
function epingles(){const W=$('carte').clientWidth,H=$('carte').clientHeight,g={}
 for(const v of vins)if(lieux[v.l].lon!=null&&passe(v,'geo')&&(!e.region||lieux[v.l].region==e.region))(g[e.region?v.l:lieux[v.l].region]??=[]).push(v)
 const P=Object.entries(g).map(([id,l])=>{const pts=e.region?[xy(lieux[id].lon,lieux[id].lat)]:Object.values(lieux).filter(q=>q.region==id&&q.lon!=null).map(q=>xy(q.lon,q.lat))
  const mx=pts.reduce((s,q)=>s+q[0],0)/pts.length,my=pts.reduce((s,q)=>s+q[1],0)/pts.length,nom=e.region?lieux[id].nom:id,r=Math.round(Math.min(30,15+Math.sqrt(som(l))*2.1))
  const X=(mx-vue.x)*vue.k,Y=(my-vue.y)*vue.k;return{id,l,nom,r,X,Y,x:X,y:Y+8,w:Math.max(2*r,nom.length*7.2+16)+4,h:2*r+20}})
 for(let n=0;n<300;n++){let ok=true
  for(let i=0;i<P.length;i++)for(let j=i+1;j<P.length;j++){const a=P[i],b=P[j],ox=(a.w+b.w)/2-Math.abs(a.x-b.x),oy=(a.h+b.h)/2-Math.abs(a.y-b.y);if(ox>0&&oy>0){ok=false
   if(ox<oy){const s=(a.x<b.x?-1:1)*(ox/2+.3);a.x+=s;b.x-=s}else{const s=(a.y<b.y?-1:1)*(oy/2+.3);a.y+=s;b.y-=s}}}
  for(const p of P){p.x=Math.max(p.w/2+4,Math.min(W-p.w/2-4,p.x));p.y=Math.max(p.h/2+(e.region?56:4),Math.min(H-p.h/2-4,p.y))}
  if(ok)break}
 $('traits').innerHTML=e.region?P.map(p=>Math.hypot(p.x-p.X,p.y-8-p.Y)>p.r-2?`<line x1="${p.X}" y1="${p.Y}" x2="${p.x}" y2="${p.y-8}"/><circle cx="${p.X}" cy="${p.Y}" r="4"/>`:'').join(''):''
 $('pins').innerHTML=P.map(p=>`<button class="pin" data-id="${esc(p.id)}" aria-pressed="${e.lieu==p.id}" aria-label="${esc(p.nom)}, ${nbt(som(p.l))}" style="left:${p.x}px;top:${p.y}px">${donut(p.l,p.r)}<span>${esc(p.nom)}</span></button>`).join('')}

function groupes(l){const t=e.tri,c=(a,b)=>(a.fin||9999)-(b.fin||9999)||(a.millesime||9999)-(b.millesime||9999)||a.nom.localeCompare(b.nom,'fr')
 const cle=v=>t=='annee'?v.millesime||0:t=='urgence'?v.urgence:t=='type'?v.type:lieux[v.l].region,m=new Map
 for(const v of[...l].sort(c)){const k=cle(v);m.has(k)?m.get(k).push(v):m.set(k,[v])}
 const rg=k=>t=='urgence'?OU.indexOf(k):t=='type'?Object.keys(TYPES).indexOf(k):k
 let g=[...m].sort((a,b)=>t=='region'?a[0].localeCompare(b[0],'fr'):rg(a[0])-rg(b[0]));if(e.inv)g.reverse()
 const fin=g.filter(x=>x[0]===0||x[0]=='hors-vin');g=g.filter(x=>!fin.includes(x)).concat(fin)
 return g.map(([k,v])=>[t=='annee'?k||'Sans millésime':t=='urgence'?URG[k]:t=='type'?TYPES[k][0]:k,v])}
function rendre(carte){
 $('tri').innerHTML=Object.entries(TRIS).map(([k,n])=>`<button data-k="${k}" aria-pressed="${e.tri==k}"${e.tri==k?` aria-label="${n}, ordre ${e.inv?'décroissant':'croissant'}, toucher pour inverser"`:''}>${n}${e.tri==k?(e.inv?' ↓':' ↑'):''}</button>`).join('')
 $('types').innerHTML=Object.entries(TYPES).map(([k,[n,c]])=>`<button data-k="${k}" aria-pressed="${e.types.includes(k)}"><i style="background:${c}"></i>${n} <b>${som(vins.filter(v=>v.type==k&&passe(v,'type')))}</b></button>`).join('')
 $('urg').innerHTML=OU.filter(k=>k).map(k=>`<button data-k="${k}" aria-pressed="${e.urg.includes(k)}">${URG[k]} <b>${som(vins.filter(v=>v.urgence==k&&passe(v,'urg')))}</b></button>`).join('')
 totaux()
 const l=vins.filter(v=>passe(v)),G=groupes(l);suite=G.flatMap(g=>g[1])
 const ou=e.lieu?lieux[e.lieu].nom:e.region
 $('nb').textContent=(ou?ou+' : ':'')+nbt(som(l))+', '+l.length+(l.length>1?' vins différents':' vin')
 $('raz').hidden=!(e.types.length||e.urg.length||e.region||e.q)
 $('liste').innerHTML=G.map(([n,a])=>`<section><h2><span>${esc(n)}</span><small>${nbt(som(a))}</small></h2><div class="grille">${a.map(v=>`<div class="carte-vin"><button class="vin" data-id="${esc(v.id)}"><div class="ph">${vignette(v)}${v.urgence==1&&e.tri!='urgence'?'<em class="u1">À boire</em>':''}</div><strong>${esc(v.nom)}</strong><span>${esc(v.appellation)}</span><span>${esc(ty(v))}, ${esc(String(an(v)).toLowerCase())}</span><div class="u">${esc(v.boire)}</div></button><div class="pas" role="group" aria-label="Quantité"><button data-pas="-1" data-id="${esc(v.id)}" aria-label="Sortir une bouteille : ${esc(v.nom)}">−</button><span>${v.quantite}</span><button data-pas="1" data-id="${esc(v.id)}" aria-label="Ajouter une bouteille : ${esc(v.nom)}">+</button></div></div>`).join('')}</div></section>`).join('')||(!vins.length?VIDE:'<p class="vide">Aucune bouteille ne correspond. Enlève un filtre ou touche « Tout afficher ».</p>')
 $('retour').hidden=!e.region
 $('aide').textContent=e.region?'Touche un lieu pour voir ses bouteilles.':'Touche une région pour zoomer. Les anneaux montrent les types de vin.'
 carte||!vue?bouge():epingles()
}
function fiche(i){pos=(i+suite.length)%suite.length;const v=suite[pos]=tous.find(x=>x.id==suite[pos].id)||suite[pos],l=v.lieu
 $('rang').textContent=`${pos+1} sur ${suite.length}`;$('prec').hidden=$('suiv').hidden=suite.length<2
 $('corps').innerHTML=`${v.photos.length?`<div class="vues" tabindex="0" aria-label="Photos">${v.photos.map((p,n)=>`<figure><img src="photos/${img(v,p)}" alt="Photo ${n+1} de ${esc(v.nom)}">${detourage(v,p)}</figure>`).join('')}</div>`:''}<div class="fiche"><h3 id="titre">${esc(v.nom)}</h3><p>${esc(v.appellation)}</p>${v.photos.length>1?`<p class="lieu">${v.photos.length} photos, à faire glisser.</p>`:''}<div class="actions">${v.quantite?'<button class="bouton plein" data-pas="-1">J’en sors une</button>':''}<button class="bouton" data-pas="1">+ 1</button><button class="bouton" id="modifier">Modifier</button></div><dl><dt>À boire</dt><dd>${esc(v.boire)}</dd><dt>Quantité</dt><dd>${v.quantite?nbt(v.quantite):'Plus aucune bouteille'}</dd><dt>Millésime</dt><dd>${esc(v.note_millesime||v.millesime||'Non indiqué')}</dd><dt>Type</dt><dd>${esc(ty(v))}</dd><dt>Lieu</dt><dd>${esc(l.nom)}${l.nom!=l.region?', '+esc(l.region):''}</dd></dl>${v.detail?`<p>${esc(v.detail)}</p>`:''}${textes(v)}${l.approx?`<p class="lieu">${esc(l.approx)}</p>`:''}${l.lon!=null&&v.quantite?'<button class="lien" id="situer">Situer sur la carte</button>':''}</div>`
 $('dlg').scrollTop=0;ouvre($('dlg'))}
// Le texte écrit dans la fiche, sinon un texte général selon l'appellation
function textes(v){const c=v.conseil||{},d=v.description||c.description,a=v.accords||c.accords
 return (d?`<h4>Description</h4><p class="texte">${esc(d)}</p>`:'')+(a?`<h4>À table</h4><p class="texte">${esc(a)}</p>`:'')
  +(d&&!v.description||a&&!v.accords?'<p class="lieu">Texte général pour ce genre de vin. Tu peux écrire le tien avec « Modifier ».</p>':'')}
const bascule=(a,k)=>a.includes(k)?a.filter(x=>x!=k):[...a,k]
const clic=(id,f)=>$(id).addEventListener('click',ev=>{const b=ev.target.closest('button');if(b){const k=b.dataset.k;f(b);if(k)$(id).querySelector(`[data-k="${k}"]`)?.focus({preventScroll:true})}})
clic('tri',b=>{const k=b.dataset.k;if(e.tri==k)e.inv=!e.inv;else{e.tri=k;e.inv=false}rendre()})
clic('types',b=>{e.types=bascule(e.types,b.dataset.k);rendre()})
clic('urg',b=>{e.urg=bascule(e.urg,+b.dataset.k);rendre()})
clic('pins',b=>{const id=b.dataset.id;if(!e.region){e.region=id;e.lieu=null;rendre(true);$('retour').focus({preventScroll:true})}else{e.lieu=id;rendre();if(suite.length)fiche(0)}})
clic('liste',b=>{if(b.dataset.pas)return pas(b.dataset.id,+b.dataset.pas);if(b.id=='ajout-vide')return formulaire();if(b.id=='import-vide')return reglages();const i=suite.findIndex(v=>v.id==b.dataset.id);if(i>=0)fiche(i)})
$('retour').onclick=()=>{e.region=e.lieu=null;rendre(true)}
$('raz').onclick=()=>{const z=!!e.region;e={...defaut,tri:e.tri,inv:e.inv};$('q').value='';rendre(z)}
$('q').oninput=()=>{e.q=$('q').value.trim();rendre()}
$('prec').onclick=()=>fiche(pos-1);$('suiv').onclick=()=>fiche(pos+1);$('ferme').onclick=()=>$('dlg').close()
$('dlg').addEventListener('click',ev=>{const b=ev.target.closest('[data-pas]');if(b)return pas(suite[pos].id,+b.dataset.pas)
 const d=ev.target.dataset;if(d.detourage)return essaie(async()=>{ev.target.disabled=true;try{await api(`photos/${d.photo}/${d.detourage}`,'POST');await charge();refait()}finally{ev.target.disabled=false}})
 if(ev.target.id=='modifier')return formulaire(suite[pos]);if(ev.target==$('dlg'))$('dlg').close();if(ev.target.id=='situer'){const v=suite[pos];$('dlg').close();e.region=v.lieu.region;e.lieu=v.l;if(!passe(v)){e.types=[];e.urg=[]}rendre(true);$('carte').scrollIntoView({block:'center'})}})
$('dlg').addEventListener('keydown',ev=>{if(ev.key=='ArrowLeft')fiche(pos-1);if(ev.key=='ArrowRight')fiche(pos+1)})

// ---------- gestion de la cave ----------
const VIDE='<div class="accueil"><p>Ta cave est vide pour le moment.</p><button class="bouton plein" id="ajout-vide">Ajouter un vin</button><button class="bouton" id="import-vide">Importer une cave</button></div>'
// La version change avec l'image : le navigateur ne montre jamais l'ancienne
const img=(v,p)=>esc(p)+'?v='+(v.infos?.[p]?.v||0)
function detourage(v,p){const i=v.infos?.[p]||{},b=(a,t)=>`<button class="bouton" data-detourage="${a}" data-photo="${esc(p)}">${t}</button>`
 return i.etat=='attente'?'<figcaption><span role="status">Détourage en cours…</span></figcaption>'
  :i.etat=='fait'?`<figcaption>${b('original','Photo d’origine')}</figcaption>`
  :i.etat=='original'?`<figcaption>${b('detoure','Détourer')}</figcaption>`
  :i.etat=='echec'?`<figcaption><span>Pas de détourage. ${esc(i.erreur)}</span>${b('detoure','Réessayer')}</figcaption>`:''}
let suivi
function surveille(){clearTimeout(suivi)
 const attend=()=>tous.some(v=>v.photos.some(p=>v.infos?.[p]?.etat=='attente'))
 if(!attend())return
 suivi=setTimeout(async()=>{try{const v=$('dlg').open&&suite[pos],avant=JSON.stringify(v&&v.infos)
   await charge()
   if(v&&$('dlg').open&&JSON.stringify(tous.find(x=>x.id==v.id)?.infos)!=avant)refait()
  }catch{surveille()}},2500)}
function refait(){const x=$('corps').querySelector('.vues')?.scrollLeft,y=$('dlg').scrollTop;fiche(pos);const n=$('corps').querySelector('.vues');if(n&&x)n.scrollLeft=x;$('dlg').scrollTop=y}
function vignette(v){return v.photos[0]?`<img loading="lazy" src="mini/${img(v,v.photos[0])}" alt="">`:''}
async function api(chemin,methode='GET',corps){
 const o={method:methode,headers:{'X-Cave':'1'}}
 if(corps instanceof FormData)o.body=corps
 else if(corps){o.body=JSON.stringify(corps);o.headers['Content-Type']='application/json'}
 let r
 try{r=await fetch('api/'+chemin,o)}catch{throw Error('Le serveur ne répond pas.')}
 const d=await r.json().catch(()=>({}))
 if(!r.ok)throw Error(d.erreur||'Le serveur a refusé ('+r.status+').')
 return d}
const lit=f=>fetch(f).then(r=>{if(!r.ok)throw Error(f);return r.json()})

function range(){vins=tous.filter(v=>v.quantite>0);lieux={}
 for(const v of tous){v.l=[v.lieu.region,v.lieu.nom,v.lieu.lon,v.lieu.lat].join('|');v.txt=net([v.nom,v.appellation,v.detail,ty(v),v.millesime||'',v.lieu.nom,v.lieu.region].join(' '))}
 for(const v of vins)lieux[v.l]=v.lieu
 if(e.region&&!Object.values(lieux).some(l=>l.region==e.region))e.region=e.lieu=null
 if(e.lieu&&!lieux[e.lieu])e.lieu=null}
function totaux(){const vin=som(vins.filter(v=>v.type!='hors-vin')),hors=som(vins)-vin
 $('total').textContent=nbt(vin)+' de vin'+(hors?`, plus ${hors} hors vin`:'')}
function affiche(){const z=e.region;range();rendre(z!=e.region);surveille()}
async function charge(){const c=await api('cave');tous=c.vins;URG=c.urgences;affiche()}
function remplace(v){const i=tous.findIndex(x=>x.id==v.id);if(i<0)tous.push(v);else tous[i]=v;affiche()}

// Bouton retour du téléphone : ferme la fenêtre ouverte au lieu de quitter l'appli
let pousse=false
function ouvre(d){if(!d.open)d.showModal();if(!pousse){history.pushState(1,'');pousse=true}}
const ouverts=()=>[$('panneau'),$('dlg')].filter(d=>d.open)
for(const d of[$('dlg'),$('panneau')])d.addEventListener('close',()=>{if(pousse&&!ouverts().length){pousse=false;history.back()}})
addEventListener('popstate',()=>{if(!pousse)return
 pousse=false;ouverts()[0]?.close()
 if(ouverts().length){history.pushState(1,'');pousse=true}})

let minuteur
function toast(texte,...boutons){const t=$('toast'),cache=()=>{if(t.matches(':popover-open'))t.hidePopover()}
 clearTimeout(minuteur);cache()
 ;(ouverts()[0]||document.body).append(t) // une fenêtre ouverte bloque tout ce qui est en dehors d'elle
 t.innerHTML='<div><span></span></div>';t.querySelector('span').textContent=texte
 for(const[nom,f]of boutons){const b=document.createElement('button');b.textContent=nom;b.onclick=()=>{cache();f()};t.firstChild.append(b)}
 t.showPopover();minuteur=setTimeout(cache,boutons.length?8000:4000)}
const essaie=async f=>{try{return await f()}catch(x){toast(x.message)}}

const encours=new Set
function pas(id,delta){return essaie(async()=>{
 if(encours.has(id))return
 encours.add(id)
 try{const r=await api(`vins/${id}/mouvements`,'POST',{delta});remplace(r.vin)
  if($('dlg').open)fiche(pos)
  const annule=['Annuler',()=>essaie(async()=>{await api('mouvements/'+r.mouvement,'DELETE');await charge();if($('dlg').open)fiche(pos)})]
  if(delta<0)toast(r.vin.quantite?`Sortie, il en reste ${r.vin.quantite}`:'C’était la dernière',['Noter',()=>note(r.mouvement,r.vin.nom)],annule)
  else toast('Une bouteille ajoutée',annule)
 }finally{encours.delete(id)}})}

function panneau(titre,html){$('p-titre').textContent=titre;$('p-corps').onclick=null;$('p-corps').innerHTML=html;ouvre($('panneau'));$('panneau').scrollTop=0}
$('p-ferme').onclick=()=>$('panneau').close()

function note(mid,nom,texte=''){
 panneau('Mon avis',`<form class="formulaire"><p>${esc(nom)}</p><label>Avec qui, avec quoi, était-ce bon ?<textarea name="note" rows="4" maxlength="1000">${esc(texte)}</textarea></label><button class="bouton plein">Enregistrer</button></form>`)
 $('p-corps').querySelector('form').onsubmit=ev=>{ev.preventDefault();essaie(async()=>{await api('mouvements/'+mid,'PATCH',{note:ev.target.note.value});$('panneau').close();toast('Avis enregistré')})}}

const jour=s=>new Date(s).toLocaleDateString('fr-FR',{day:'numeric',month:'long',year:'numeric'})
function journal(){return essaie(async()=>{const h=await api('historique')
 panneau('Journal',h.length?`<ul class="journal">${h.map((m,i)=>`<li>${vignette(m)||'<span></span>'}<button data-i="${i}"><span>${esc(m.nom)}${m.millesime?' '+m.millesime:''}</span><small>${jour(m.quand)}${m.note?' · '+esc(m.note):''}</small></button><b>${m.delta>0?'+':'−'}${Math.abs(m.delta)}</b></li>`).join('')}</ul>`:'<p class="vide">Les bouteilles ajoutées et sorties apparaîtront ici.</p>')
 $('p-corps').onclick=ev=>{const b=ev.target.closest('[data-i]');if(b)mouvement(h[b.dataset.i])}})}
function mouvement(m){
 panneau(m.nom,`<div class="formulaire"><p>${m.delta>0?'Ajout':'Sortie'} de ${nbt(Math.abs(m.delta))}, le ${jour(m.quand)}.</p>${m.note?`<p>${esc(m.note)}</p>`:''}<button class="bouton" id="j-note">${m.note?'Modifier l’avis':'Noter un avis'}</button><button class="bouton" id="j-fiche">Voir la fiche</button><button class="bouton danger" id="j-annule">Annuler ce mouvement</button></div>`)
 $('j-note').onclick=()=>note(m.id,m.nom,m.note)
 $('j-fiche').onclick=()=>{$('panneau').close();suite=[tous.find(x=>x.id==m.vin)];fiche(0)}
 $('j-annule').onclick=()=>essaie(async()=>{await api('mouvements/'+m.id,'DELETE');await charge();await journal();toast('Mouvement annulé')})}

function formulaire(v){
 const neuf=!v,o=v||{nom:'',appellation:'',type:'rouge',style:'',quantite:1,detail:'',photos:[]}
 let lieu=o.lieu,photos=[...o.photos],nouvelles=[],type=o.type,cree=v
 const liste=(id,a)=>`<datalist id="${id}">${[...new Set(a)].filter(Boolean).sort((x,y)=>x.localeCompare(y,'fr')).map(x=>`<option value="${esc(x)}">`).join('')}</datalist>`
 const regions=Object.keys(ref.regions).sort((a,b)=>a=='Autre'?1:b=='Autre'?-1:a.localeCompare(b,'fr'))
 const annee=(nom,titre,val,min)=>`<label>${titre}<input name="${nom}" type="number" inputmode="numeric" min="${min}" max="2200" placeholder="année" value="${val||''}"></label>`
 panneau(neuf?'Ajouter un vin':'Modifier',`<form class="formulaire">
 <div class="champ"><span>Photos</span><div class="vignettes" id="f-photos"></div><div class="actions" style="margin:0"><span class="bouton photo-plus">Prendre une photo<input type="file" accept="image/*" capture="environment" aria-label="Prendre une photo"></span><span class="bouton photo-plus">Choisir<input type="file" accept="image/*" multiple aria-label="Choisir des photos"></span></div><small>Le fond est retiré tout seul après l’ajout. Le mieux : la bouteille entière, posée devant un mur clair, sans la tenir.</small></div>
 <label>Nom du vin ou du domaine<input name="nom" required maxlength="200" list="d-noms" autocomplete="off" value="${esc(o.nom)}"></label>
 <label>Appellation<input name="appellation" maxlength="200" list="d-app" autocomplete="off" value="${esc(o.appellation)}"></label>
 <div class="champ"><span>Type</span><div class="puces" id="f-type">${Object.entries(TYPES).map(([k,[n,c]])=>`<button type="button" data-k="${k}" aria-pressed="${k==type}"><i style="background:${c}"></i>${n}</button>`).join('')}</div></div>
 <div class="deux"><label>Millésime<input name="millesime" type="number" inputmode="numeric" min="1800" max="2100" placeholder="année" value="${o.millesime||''}"></label><label>Quantité<input name="quantite" type="number" inputmode="numeric" min="0" max="9999" required value="${o.quantite}"></label></div>
 <div class="deux">${annee('debut','À boire à partir de',o.debut,1900)}${annee('fin','jusqu’à fin',o.fin,1900)}</div>
 <label class="coche"><input type="checkbox" name="premier"${o.premier?' checked':''}>À ouvrir en premier</label>
 <label>Région sur la carte<select name="region"><option value="">À choisir</option>${regions.map(r=>`<option>${r}</option>`).join('')}</select><small id="f-lieu"></small></label>
 <label>Style<input name="style" maxlength="60" placeholder="liquoreux, brut, magnum…" value="${esc(o.style)}"></label>
 <label>Description<textarea name="description" rows="4" maxlength="2000" placeholder="${esc(o.conseil?.description||'Laisse vide pour un texte général selon l’appellation.')}">${esc(o.description||'')}</textarea></label>
 <label>À table<textarea name="accords" rows="3" maxlength="2000" placeholder="${esc(o.conseil?.accords||'Laisse vide pour des plats proposés selon l’appellation.')}">${esc(o.accords||'')}</textarea></label>
 <label>Notes<textarea name="detail" rows="3" maxlength="2000">${esc(o.detail)}</textarea></label>
 <p class="erreur" id="f-erreur" role="alert" hidden></p>
 <button class="bouton plein" id="f-ok">${neuf?'Ajouter à la cave':'Enregistrer'}</button>${neuf?'':'<button type="button" class="bouton danger" id="f-sup">Supprimer cette fiche</button>'}
 </form>${liste('d-noms',tous.map(x=>x.nom))}${liste('d-app',[...Object.keys(ref.appellations),...tous.map(x=>x.appellation)])}`)
 const F=$('p-corps').querySelector('form'),champ=x=>F.elements[x]
 const montre=()=>{champ('region').value=lieu?.region||'';$('f-lieu').textContent=!lieu?'':lieu.lon==null?'Hors de la carte.':'Placé à : '+lieu.nom+'.'}
 const dessine=()=>{$('f-photos').innerHTML=photos.map((p,i)=>`<figure><img src="mini/${img(cree||o,p)}" alt="Photo ${i+1}">${i?`<button type="button" data-une="${i}">En premier</button>`:''}<button type="button" data-moins="${i}">Enlever</button></figure>`).join('')+nouvelles.map((n,i)=>`<figure><img src="${n.url}" alt="Nouvelle photo"><button type="button" data-non="${i}">Enlever</button></figure>`).join('')}
 const choisit=k=>{type=k;for(const b of $('f-type').children)b.setAttribute('aria-pressed',b.dataset.k==k)}
 dessine();montre()
 $('f-type').onclick=ev=>{const b=ev.target.closest('button');if(b)choisit(b.dataset.k)}
 $('f-photos').onclick=ev=>{const d=ev.target.dataset
  if(d.une)photos.unshift(...photos.splice(+d.une,1));else if(d.moins)photos.splice(+d.moins,1);else if(d.non)nouvelles.splice(+d.non,1);else return
  dessine()}
 for(const i of F.querySelectorAll('[type=file]'))i.onchange=()=>{for(const f of i.files)nouvelles.push({f,url:URL.createObjectURL(f)});i.value='';dessine()}
 champ('appellation').onchange=()=>{const a=net(champ('appellation').value.trim());if(!a)return
  const k=Object.keys(ref.appellations).find(x=>net(x)==a),m=tous.find(x=>net(x.appellation)==a)
  if(k){const[region,lon,lat]=ref.appellations[k];lieu={nom:k,region,lon,lat,approx:'Placé au centre de l’appellation.'}}
  else if(m)lieu=m.lieu
  montre()}
 // Autre millésime d'un vin déjà connu : on reprend sa fiche
 champ('nom').onchange=()=>{const m=neuf&&tous.find(x=>net(x.nom)==net(champ('nom').value.trim()))
  if(m&&!champ('appellation').value){champ('appellation').value=m.appellation;champ('style').value=m.style;choisit(m.type);lieu=m.lieu;montre()}}
 champ('region').onchange=()=>{const r=champ('region').value,c=ref.regions[r]
  lieu=r?{nom:r,region:r,lon:c?.[0]??null,lat:c?.[1]??null,approx:c?'Commune inconnue : placé au centre de la région.':''}:null;montre()}
 F.onsubmit=async ev=>{ev.preventDefault();const E=$('f-erreur'),ok=$('f-ok'),n=x=>champ(x).value?+champ(x).value:null
  E.hidden=true
  if(!lieu){E.textContent='Choisis une région pour placer le vin sur la carte.';E.hidden=false;champ('region').focus();return}
  ok.disabled=true
  const corps={nom:champ('nom').value,appellation:champ('appellation').value,type,style:champ('style').value,millesime:n('millesime'),
   note_millesime:n('millesime')==(o.millesime||null)?o.note_millesime||'':'',quantite:+champ('quantite').value,debut:n('debut'),fin:n('fin'),
   premier:champ('premier').checked,detail:champ('detail').value,description:champ('description').value,accords:champ('accords').value,lieu}
  try{
   cree=cree?await api('vins/'+cree.id,'PUT',corps):await api('vins','POST',corps)
   if(photos.join()!=cree.photos.join())cree=await api(`vins/${cree.id}/photos`,'PUT',{photos})
   while(nouvelles.length){const d=new FormData;d.append('photo',nouvelles[0].f)
    cree=await api(`vins/${cree.id}/photos`,'POST',d);photos=[...cree.photos];nouvelles.shift()}
   $('panneau').close();remplace(cree);if($('dlg').open)fiche(pos)
   toast(neuf?'Vin ajouté à la cave':'Fiche enregistrée')
  }catch(x){if(cree){remplace(cree);dessine()}
   E.textContent=(neuf&&cree?'Le vin est enregistré, mais une photo manque. ':'')+x.message;E.hidden=false;ok.disabled=false}}
 if(!neuf)$('f-sup').onclick=ev=>{const b=ev.target
  if(!b.dataset.sur){b.dataset.sur=1;b.textContent='Effacer aussi photos et journal ? Touche pour confirmer';return}
  essaie(async()=>{await api('vins/'+v.id,'DELETE');$('panneau').close();$('dlg').close();await charge();toast('Fiche supprimée')})}}

function reglages(){const natif=window.CaveNative
 panneau('Réglages',`<div class="formulaire">
 <section class="reglage"><h4>Sauvegarder la cave</h4><p class="aidef">Un fichier avec tous les vins, le journal et les photos.</p><a class="bouton" href="api/export" download>Exporter</a></section>
 <section class="reglage"><h4>Importer une cave</h4><p class="aidef">${tous.length?'Un export remplace toute la cave actuelle. Un fichier qui n’a que des photos ou des textes ne change rien d’autre.':'Choisis le fichier cave.zip.'}</p><input type="file" id="r-fichier" accept=".zip,application/zip,application/octet-stream" aria-label="Fichier à importer"><button class="bouton" id="r-import" disabled>${'Importer'}</button></section>
 <section class="reglage"><h4>Mise à jour</h4><p class="aidef" id="r-maj">…</p><label class="coche"><input type="checkbox" id="r-auto">Installer les nouveautés la nuit</label><button class="bouton" id="r-verifie">Vérifier maintenant</button><button class="bouton plein" id="r-installe" hidden>Installer</button></section>
 <section class="reglage"><h4>Appli Android</h4>${natif?`<p class="aidef">Version ${esc(natif.appVersion())}, connectée à ${esc(natif.serverUrl())}</p><button class="bouton" id="r-adresse">Changer l’adresse du serveur</button><button class="bouton" id="r-apk">Chercher une nouvelle version</button>`:'<a class="bouton" href="https://github.com/matgiro/cave-manager/releases/download/apk/Cave.apk">Télécharger Cave.apk</a>'}</section></div>`)
 $('r-fichier').onchange=()=>$('r-import').disabled=!$('r-fichier').files.length
 $('r-import').onclick=ev=>essaie(async()=>{const b=ev.target,nom=b.textContent;b.disabled=true;b.textContent='Import en cours…'
  const d=new FormData;d.append('fichier',$('r-fichier').files[0])
  try{const r=await api('import','POST',d);$('panneau').close();e={...defaut};$('q').value='';await charge();toast('textes' in r?(r.textes?r.textes+' fiches complétées':'Ces fiches avaient déjà leurs textes'):r.photos?r.photos+' photos remplacées':r.vins+' vins importés')
  }
  finally{b.textContent=nom;b.disabled=false}})
 const maj=m=>{$('r-maj').textContent=!m.possible?'Disponible seulement sur le CasaOS.':m.refusee?'La dernière version n’a pas démarré : la précédente a été remise.':m.nouvelle?'Nouvelle version : '+m.titre:`Version ${m.version||'inconnue'}${m.verifie?', à jour':''}.`
  $('r-auto').checked=m.auto;$('r-auto').disabled=$('r-verifie').disabled=!m.possible;$('r-installe').hidden=!m.nouvelle}
 essaie(async()=>maj(await api('maj')))
 $('r-auto').onchange=ev=>essaie(async()=>maj(await api('maj/auto','POST',{auto:ev.target.checked})))
 $('r-verifie').onclick=()=>essaie(async()=>maj(await api('maj/verifie','POST')))
 $('r-installe').onclick=ev=>essaie(async()=>{ev.target.disabled=true
  try{await api('maj/installe','POST');$('r-maj').textContent='Installation… la page se recharge toute seule.';attend()}
  catch(x){ev.target.disabled=false;throw x}})
 if(natif){$('r-adresse').onclick=()=>natif.changeServer();$('r-apk').onclick=()=>natif.checkUpdate()}}
function attend(n=0){setTimeout(async()=>{
 try{if(n>1&&(await fetch('sante')).ok)return location.reload()}catch{/* le serveur redémarre */}
 if(n<60)attend(n+1)},4000)}

$('b-ajout').onclick=()=>formulaire();$('b-journal').onclick=()=>journal();$('b-reglages').onclick=()=>reglages()
addEventListener('visibilitychange',()=>{if(!document.hidden&&!ouverts().length)charge().catch(()=>{})})
try{
 const[m,a]=await Promise.all([lit('carte.json'),lit('appellations.json')]);ref=a
 const p=x=>x.map(d=>`<path d="${esc(d)}"/>`).join('')
 document.querySelector('.autres').innerHTML=p(m.autres);document.querySelector('.pays').innerHTML=p(m.it)+p(m.fr)
 await charge()
 new ResizeObserver(()=>{cancelAnimationFrame(anim);pose(cible=cadre());epingles()}).observe($('carte'))
}catch(x){console.error(x);$('total').textContent='La cave n’a pas pu se charger. Recharge la page.'}
