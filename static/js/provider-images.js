(function(){
const cache=new Map();
const normalize=s=>(s||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9 ]/g,' ').replace(/\s+/g,' ').trim();
async function lookup(name){
 const key=normalize(name);if(key.length<3)return null;if(cache.has(key))return cache.get(key);
 const search=key.replace(/\b(distribuciones|comercial|barranquilla|atlantico)\b/g,'').trim()||key;
 const params=new URLSearchParams({action:'query',format:'json',origin:'*',generator:'search',gsrsearch:search+' logo',gsrnamespace:'6',gsrlimit:'8',prop:'imageinfo',iiprop:'url|mime',iiurlwidth:'160'});
 try{
 const response=await fetch('https://commons.wikimedia.org/w/api.php?'+params,{mode:'cors'});if(!response.ok)throw new Error('Sin resultados');
 const data=await response.json();const pages=Object.values(data.query?.pages||{});
 const words=search.split(' ').filter(w=>w.length>2 && !['grupo','productos'].includes(w));
 const chosen=pages.find(p=>{const t=normalize(p.title);return t.includes('logo')&&words.some(w=>t.includes(w))&&p.imageinfo?.[0]?.mime?.startsWith('image/');});
 const url=chosen?.imageinfo?.[0]?.thumburl||chosen?.imageinfo?.[0]?.url||null;
 const safe=url && /^https:\/\/(upload\.wikimedia\.org|commons\.wikimedia\.org)\//.test(url)?url:null;
 cache.set(key,safe);return safe;
 }catch(_){cache.set(key,null);return null;}
}
function render(el,url){if(!url)return;const img=new Image();img.alt='Logo del proveedor';img.loading='lazy';img.onload=()=>{el.replaceChildren(img);el.classList.add('has-image');};img.src=url;}
document.addEventListener('DOMContentLoaded',()=>{
 document.querySelectorAll('[data-provider-image]').forEach(async el=>render(el,await lookup(el.dataset.providerImage)));
 const name=document.getElementById('nombreProveedor'),preview=document.getElementById('providerLogoPreview');
 if(name&&preview){let timer;name.addEventListener('input',()=>{clearTimeout(timer);preview.innerHTML='<i class="bi bi-truck"></i>';preview.classList.remove('has-image');timer=setTimeout(async()=>{const value=name.value;const url=await lookup(value);if(value===name.value)render(preview,url);},500);});if(name.value)lookup(name.value).then(url=>render(preview,url));}
});
})();