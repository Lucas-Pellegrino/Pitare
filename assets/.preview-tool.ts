// OUTIL DE PREVISUALISATION SVG (temporaire) — à lire, pas à livrer.
// Usage dans run_typescript :
//   const shapes = [ {type:'rect',x:2,y:14,w:7,h:44}, {type:'ring',cx:15,cy:29,ri:6.5,re:10},
//                    {type:'circle',cx:38,cy:8,r:2.2}, {type:'poly',pts:[[0,0],[10,0],[5,8]],tx:38,ty:7,rot:-8} ];
//   const { pngBase64 } = await preview(shapes, 158, 62, [0x0f,0x11,0x15], [0xf2,0xf4,0xf8]);
//   return { pngBase64 };
// puis en bash :  sed -n 's/.*"pngBase64": "\([^"]*\)".*/\1/p' <fichier-resultat.json> | tr -d '\n' | base64 -d > assets/.preview.png
// puis read_file sur assets/.preview.png pour VOIR le rendu. Itérer. Ne JAMAIS mettre d'image/base64 dans une réponse texte.

type Shape =
  | { type: 'rect'; x: number; y: number; w: number; h: number; tx?: number; ty?: number; rot?: number }
  | { type: 'ring'; cx: number; cy: number; ri: number; re: number }
  | { type: 'circle'; cx: number; cy: number; r: number }
  | { type: 'poly'; pts: [number, number][]; tx?: number; ty?: number; rot?: number };

async function preview(shapes: Shape[], W: number, H: number, bg: number[], ink: number[], S = 3): Promise<{ pngBase64: string }> {
  const w = W * S, h = H * S;
  const img = new Uint8Array(w * h * 3);
  for (let i = 0; i < w * h; i++) { img[i*3]=bg[0]; img[i*3+1]=bg[1]; img[i*3+2]=bg[2]; }
  const inRect=(x:number,y:number,rx:number,ry:number,rw:number,rh:number)=>x>=rx&&x<=rx+rw&&y>=ry&&y<=ry+rh;
  const ring=(x:number,y:number,cx:number,cy:number,ri:number,re:number)=>{const d=Math.hypot(x-cx,y-cy);return d>=ri&&d<=re;};
  function pip(px:number,py:number,pts:{x:number,y:number}[]){let ins=false;for(let i=0,j=pts.length-1;i<pts.length;j=i++){const xi=pts[i].x,yi=pts[i].y,xj=pts[j].x,yj=pts[j].y;if(((yi>py)!==(yj>py))&&(px<(xj-xi)*(py-yi)/(yj-yi)+xi))ins=!ins;}return ins;}
  function xform(s:Shape,px:number,py:number):[number,number]{
    let x=px,y=py;
    if(s.type==='rect'){x-= (s.tx??0); y-=(s.ty??0);}
    if(s.type==='poly'){x-=(s.tx??0); y-=(s.ty??0);}
    const r=((s.rot??0)*Math.PI/180), c=Math.cos(r), sn=Math.sin(r);
    return [x*c-y*sn, x*sn+y*c];
  }
  for(let py=0;py<h;py++) for(let px=0;px<w;px++){
    const X=(px+0.5)/S, Y=(py+0.5)/S;
    let on=false;
    for(const s of shapes){
      if(s.type==='rect'){const [x,y]=xform(s,X,Y); if(inRect(x,y,s.x,s.y,s.w,s.h)){on=true;break;}}
      else if(s.type==='ring'){if(ring(X,Y,s.cx,s.cy,s.ri,s.re)){on=true;break;}}
      else if(s.type==='circle'){if(Math.hypot(X-s.cx,Y-s.cy)<=s.r){on=true;break;}}
      else if(s.type==='poly'){const [x,y]=xform(s,X,Y);const pts=s.pts.map(p=>({x:p[0]+ (s.tx??0)*0, y:p[1]})); // poly: pts déjà absolus si tx/ty=0
        const abs=s.pts.map(p=>({x:p[0]+(s.tx??0), y:p[1]+(s.ty??0)}));
        const r=((s.rot??0)*Math.PI/180), c=Math.cos(r), sn=Math.sin(r);
        const cx=(s.tx??0), cy=(s.ty??0);
        const rot=abs.map(p=>({x:cx+(p.x-cx)*c-(p.y-cy)*sn, y:cy+(p.x-cx)*sn+(p.y-cy)*c}));
        if(pip(X,Y,rot)){on=true;break;}}
    }
    if(on){const o=(py*w+px)*3; img[o]=ink[0];img[o+1]=ink[1];img[o+2]=ink[2];}
  }
  function crc32(buf:Uint8Array){const t:number[]=[];for(let i=0;i<256;i++){let c=i;for(let k=0;k<8;k++)c=c&1?0xEDB88320^(c>>>1):c>>>1;t[i]=c>>>0;}let c=0xFFFFFFFF;for(const b of buf)c=t[(c^b)&0xFF]^(c>>>8);return (c^0xFFFFFFFF)>>>0;}
  function adler32(buf:Uint8Array){let a=1,b=0;for(const x of buf){a=(a+x)%65521;b=(b+a)%65521;}return ((b<<16)|a)>>>0;}
  function chunk(type:string,data:Uint8Array){const out=new Uint8Array(12+data.length);const dv=new DataView(out.buffer);dv.setUint32(0,data.length);for(let i=0;i<4;i++)out[4+i]=type.charCodeAt(i);out.set(data,8);dv.setUint32(8+data.length,crc32(out.subarray(4,8+data.length)));return out;}
  const raw=new Uint8Array((w*3+1)*h);
  for(let y=0;y<h;y++){raw[y*(w*3+1)]=0;for(let i=0;i<w*3;i++)raw[y*(w*3+1)+1+i]=img[y*w*3+i];}
  const blocks=Math.ceil(raw.length/65535); const z=new Uint8Array(2+blocks*5+raw.length+4);
  z[0]=0x78;z[1]=0x01;let o=2;
  for(let i=0;i<blocks;i++){const len=Math.min(65535,raw.length-i*65535);z[o++]=(i===blocks-1)?1:0;z[o++]=len&0xFF;z[o++]=(len>>8)&0xFF;z[o++]=~len&0xFF;z[o++]=(~len>>8)&0xFF;for(let j=0;j<len;j++)z[o+j]=raw[i*65535+j];o+=len;}
  new DataView(z.buffer).setUint32(o, adler32(raw));
  const ihdr=new Uint8Array(13); const idv=new DataView(ihdr.buffer); idv.setUint32(0,w);idv.setUint32(4,h);ihdr[8]=8;ihdr[9]=2;
  const parts=[new Uint8Array([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),chunk('IDAT',z),chunk('IEND',new Uint8Array(0))];
  let total=0; for(const p of parts) total+=p.length;
  const png=new Uint8Array(total); let off=0; for(const p of parts){png.set(p,off);off+=p.length;}
  const B64='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  let b64='';
  for(let i=0;i<png.length;i+=3){
    const b0=png[i], b1=i+1<png.length?png[i+1]:0, b2=i+2<png.length?png[i+2]:0;
    b64+=B64[b0>>2]+B64[((b0&3)<<4)|(b1>>4)]+(i+1<png.length?B64[((b1&15)<<2)|(b2>>6)]:'=')+(i+2<png.length?B64[b2&63]:'=');
  }
  return { pngBase64: b64 };
}
