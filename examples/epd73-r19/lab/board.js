import * as T from '../../../05-pcb-layout/easyeda-pcb-layout/assets/vendor/three.module.min.js';

// Display mesh, scaled to the public R19 layer artwork. Depth and spacing are illustrative.
function boardShape() {
  const s = new T.Shape();
  s.moveTo(200,0);
  s.lineTo(2405,0);
  s.absarc(2405,200,200,-Math.PI/2,0,false);
  s.lineTo(2605,1905);
  s.absarc(2405,1905,200,0,Math.PI/2,false);
  s.lineTo(2130,2105);
  s.lineTo(2130,1876);
  s.absarc(2100,1876,30,0,-Math.PI/2,true);
  s.lineTo(860,1846);
  s.absarc(860,1876,30,-Math.PI/2,-Math.PI,true);
  s.lineTo(830,2105);
  s.lineTo(200,2105);
  s.absarc(200,1905,200,Math.PI/2,Math.PI,false);
  s.lineTo(0,200);
  s.absarc(200,200,200,Math.PI,Math.PI*1.5,false);
  for (const x of [180,2430]) for (const y of [180,1940]) {
    const hole = new T.Path();
    hole.absarc(x,y,34,0,Math.PI*2,true);
    s.holes.push(hole);
  }
  return s;
}

export async function createBoard(holder, capture=false) {
  const renderer = new T.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:capture});
  renderer.setPixelRatio(capture ? 1 : Math.min(devicePixelRatio,2));
  const scene = new T.Scene(), camera = new T.OrthographicCamera(-1,1,1,-1,1,30000);
  camera.position.z=12000;
  const group=new T.Group();
  scene.add(group);
  const shape=boardShape();
  const base=new T.ExtrudeGeometry(shape,{depth:62,bevelEnabled:false,curveSegments:28});
  base.translate(-1302.5,-1052.5,-31);
  const edge=new T.Mesh(base,[new T.MeshBasicMaterial({color:0x1c4744}),new T.MeshBasicMaterial({color:0xbd9a55})]);
  group.add(edge);
  const surfaces=[false,true].map(bottom=>{
    const g=new T.ShapeGeometry(shape,28);
    const {position,uv}=g.attributes;
    for(let i=0;i<position.count;i++) {
      const x=position.getX(i)/2605;
      uv.setXY(i,bottom?1-x:x,position.getY(i)/2105);
    }
    g.translate(-1302.5,-1052.5,0);
    const face=new T.Mesh(g,new T.MeshBasicMaterial({side:T.DoubleSide}));
    group.add(face);
    return face;
  });
  const textures={};
  async function load(file, pair) {
    const im=new Image();
    im.src='images/'+file+'.webp';
    await im.decode();
    return pair.map(k=>{
      const canvas=document.createElement('canvas');
      const [x,y,w,h]=k===null?[75,75,2605,2105]:[(42+k*595)*1.75,84*1.75,2605*.199*1.75,2105*.199*1.75];
      canvas.width=Math.round(w);canvas.height=Math.round(h);
      canvas.getContext('2d').drawImage(im,x,y,w,h,0,0,canvas.width,canvas.height);
      const tex=new T.CanvasTexture(canvas);
      tex.colorSpace=T.SRGBColorSpace;
      tex.anisotropy=Math.min(8,renderer.capabilities.getMaxAnisotropy());
      return tex;
    });
  }
  const ready=Promise.all(['web','tf','clock','usb'].map(async key=>{textures[key]=await load('net-'+key,[0,1])}));
  textures.all=(await Promise.all([load('top',[null]),load('bottom',[null])])).flat();
  let width=0,height=0;
  const draw=({x=0,y=0,z=0,zoom=1,split=0,mode='all',panX=0,panY=0})=>{
    const w=holder.clientWidth,h=holder.clientHeight;
    if(!w||!h)return;
    if(w!==width||h!==height){
      renderer.setSize(w,h,false);
      width=w;height=h;
    }
    group.rotation.set(x,y,z,'XYZ');
    const axes=new T.Matrix4().makeRotationFromEuler(group.rotation).elements;
    const extent=i=>Math.abs(axes[i])*2605+Math.abs(axes[i+4])*2105+Math.abs(axes[i+8])*(64+split*1420);
    const unit=Math.min(w/3030,h/2440,w/(1.04*extent(0)),h/(1.04*extent(1)))*zoom;
    Object.assign(camera,{left:-w/(2*unit),right:w/(2*unit),top:h/(2*unit),bottom:-h/(2*unit)});
    camera.updateProjectionMatrix();
    group.position.set(panX/unit,-panY/unit,0);
    edge.visible=split<.01;
    surfaces.forEach((face,i)=>{
      face.position.z=(i?-1:1)*(32+split*710);
      face.material.map=(textures[mode]||textures.all)[i];

    });
    renderer.render(scene,camera);
  };
  holder.appendChild(renderer.domElement);
  return {draw,ready,canvas:renderer.domElement};
}
