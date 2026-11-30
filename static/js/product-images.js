(function(){
 const cache=new Map();
 const detailsCache=new Map();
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
 async function getDetails(code){
  const barcode=String(code||'').trim();
  if(!/^\\d{8,14}$/.test(barcode))return null;
  if(detailsCache.has(barcode))return detailsCache.get(barcode);
  try{
   const res=await fetch('https://world.openfoodfacts.org/api/v2/product/'+encodeURIComponent(barcode)+'.json?fields=code,product_name,product_name_es,brands,categories_tags,image_front_small_url');
   const data=await res.json();
   const product=data.status===1&&String(data.product?.code)===barcode?data.product:null;
   detailsCache.set(barcode,product);return product;
  }catch(_){return null;}
 }
 document.addEventListener('DOMContentLoaded',()=>{
   document.querySelectorAll('img[data-product-barcode]').forEach(img=>setImage(img,img.dataset.productBarcode));
   const codeInput=document.getElementById('codigo_barras'),preview=document.getElementById('previewImg');
   if(codeInput&&preview){let timer;codeInput.addEventListener('input',()=>{
     clearTimeout(timer);timer=setTimeout(async()=>{
    const code=codeInput.value;
    if(!document.getElementById('imagenInput')?.files?.length)setImage(preview,code);
    const product=await getDetails(code);
    if(!product||codeInput.value!==code)return;
    const nameField=document.querySelector('input[name="nombre"]');
    if(nameField&&!nameField.value.trim())nameField.value=product.product_name_es||product.product_name||'';
    const descField=document.querySelector('textarea[name="descripcion"]');
    if(descField&&!descField.value.trim()&&product.brands)descField.value='Marca: '+product.brands;
   },450);
   });}
 });
})();