(function(){
 const cache=new Map();
 async function getProductImage(code){
   const barcode=String(code||'').trim();
   if(!/^\d{8,14}$/.test(barcode))return null;
   if(cache.has(barcode))return cache.get(barcode);
   try{
     const response=await fetch('https://world.openfoodfacts.org/api/v2/product/'+encodeURIComponent(barcode)+'.json?fields=code,image_front_small_url,image_front_url,image_url');
     if(!response.ok)throw new Error('No disponible');
     const data=await response.json();
     const p=data.product||{};
     const url=data.status===1 && String(p.code||'')===barcode
       ?(p.image_front_small_url||p.image_front_url||p.image_url):null;
     const safe=url && /^https:\/\/images\.openfoodfacts\.org\//.test(url)?url:null;
     cache.set(barcode,safe);return safe;
   }catch(_){cache.set(barcode,null);return null;}
 }
 async function setImage(img,code){
   const url=await getProductImage(code);
   if(!url)return;
   const probe=new Image();
   probe.onload=()=>{img.src=url;img.classList.add('product-remote-image');};
   probe.src=url;
 }
 document.addEventListener('DOMContentLoaded',()=>{
   document.querySelectorAll('img[data-product-barcode]').forEach(img=>setImage(img,img.dataset.productBarcode));
   const codeInput=document.getElementById('codigo_barras'),preview=document.getElementById('previewImg');
   if(codeInput&&preview){let timer;codeInput.addEventListener('input',()=>{
     clearTimeout(timer);timer=setTimeout(()=>{if(!document.getElementById('imagenInput')?.files?.length)setImage(preview,codeInput.value);},450);
   });}
 });
})();