// Three.js r169, served locally. The camera looks down -Z. The character's
// right hand appears on the left of the screen, as in an unmirrored call.
import * as T from './three.module.min.js';
import {sample} from './motions.js';

const v = (...values) => new T.Vector3(...values);
const up = v(0,1,0);
const skin = 0xde9366, hair = 0x261e29, shirt = 0x186478, trim = 0x64d5c1;

function orientation([, direction, normal]) {
  const y = v(...direction).normalize();
  const x = y.clone().cross(v(...normal)).normalize();
  return new T.Quaternion().setFromRotationMatrix(new T.Matrix4().makeBasis(x,y,x.clone().cross(y)));
}

// Two-bone IK. The elbow moves on a circle around the shoulder-wrist
// axis. Project a downward/outward pole onto its plane to avoid flips.
export function elbow(shoulder, wrist, side) {
  const axis = wrist.clone().sub(shoulder);
  const distance = axis.length();
  axis.normalize();
  const pole = v(side*.67,-1.12,-.45);
  pole.addScaledVector(axis,-pole.dot(axis)).normalize();
  const radius = Math.sqrt(Math.max(0, 1.04**2 - distance**2/4));
  return shoulder.clone().lerp(wrist,.5).addScaledVector(pole,radius);
}

export function createRig(canvas, onLost) {
  const context = canvas.getContext('webgl2', {alpha:true, antialias:true});
  if (!context) return null;
  const renderer = new T.WebGLRenderer({canvas, context, alpha:true, antialias:true});
  canvas.addEventListener('webglcontextlost', onLost, {once:true});
  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-2.05,2.05,2.03,-2.07,.1,20);
  camera.position.z = 8;
  scene.add(new T.HemisphereLight(0xfff8ef,0xffe2d9,1.65));
  function light(color, power, pos) {
    const lamp = new T.DirectionalLight(color,power);
    lamp.position.set(...pos);
    scene.add(lamp);
  }
  light(0xfff4e2,2.05,[-3,5,4]);
  light(0xb6edff,2.8,[2,3,-3]);

  const sphere = new T.SphereGeometry(1,28,20);
  const small = new T.SphereGeometry(1,12,10);
  const materials = new Map();
  function mesh(parent, geometry, color) {
    if (!materials.has(color)) materials.set(color,new T.MeshStandardMaterial({color, roughness:.76}));
    const object = new T.Mesh(geometry,materials.get(color));
    parent.add(object);
    return object;
  }
  function oval(parent, color, pos, size, angle=0) {
    const m = mesh(parent,Math.max(...size) < .09 ? small : sphere,color);
    m.position.set(...pos);
    m.scale.set(...size);
    m.rotation.z = angle;
    return m;
  }
  function link(parent, color, r1, r2) {
    const m = mesh(parent,new T.CylinderGeometry(r2,r1,1,16),color);
    return (a,b) => {
      m.position.copy(a).lerp(b,.5);
      m.scale.y = a.distanceTo(b);
      m.quaternion.setFromUnitVectors(up,b.clone().sub(a).normalize());
    };
  }
  function arc(parent, color, radius, points) {
    const curve = new T.CatmullRomCurve3(points.map(p=>v(...p)));
    return mesh(parent,new T.TubeGeometry(curve,20,radius,8),color);
  }

  // Tailored torso with a shallow V collar.
  const profile = [[.89,-2.4],[.81,-1.42],[.89,-.64],[.95,-.21],
                   [.93,-.04],[.85,.085],[.69,.15],[.34,.22],[.22,.22]];
  const body = mesh(scene,new T.LatheGeometry(profile.map(p=>new T.Vector2(...p)),48),shirt);
  body.scale.z = .51;
  oval(scene,skin,[0,.31,0],[.239,.45,.23]);
  oval(scene,skin,[0,.155,.049],[.31,.16,.25]);
  const head = new T.Group();
  head.position.y = .87;
  scene.add(head);
  oval(head,hair,[0,.046,-.105],[.524,.638,.483]);
  const face = mesh(head, sphere.clone(), skin);
  const positions = face.geometry.attributes.position;
  for (let i = 0; i < positions.count; i++) {
    const jaw = Math.max(0, -positions.getY(i));
    positions.setX(i, positions.getX(i)*(1-.085*jaw));
    positions.setZ(i, positions.getZ(i)+.175*jaw*jaw);
  }
  face.geometry.computeVertexNormals();
  face.scale.set(.471,.587,.475);
  oval(head,hair,[-.156,.45,.167],[.402,.208,.312],.35);
  oval(head,hair,[.305,.391,.139],[.257,.164,.289],-.69);
  oval(head,skin,[0,-.075,.466],[.063,.079,.068]);
  const mouth = arc(head,0x813f39,.014,[[-.122,-.237,.434],[0,-.261,.446],[.122,-.237,.434]]);
  const brows = [];
  for (const s of [-1,1]) {
    arc(scene,trim,.028,[[s*.37,.20,.123],[s*.27,.088,.421],[0,-.153,.49]]);
    oval(head,skin,[s*.458,-.046,.003],[.085,.137,.081]);
    oval(head,0xa95c45,[s*.488,-.046,.062],[.035,.073,.024]);
    oval(head,hair,[s*.445,.193,.038],[.066,.206,.146],s*.23);
    oval(head,0xfff8eb,[s*.182,.028,.426],[.099,.073,.042]);
    oval(head,0x312431,[s*.172,.031,.459],[.051,.064,.026]);
    oval(head,0xffffff,[s*.172-.013,.052,.482],[.013,.013,.009]);
    brows.push(arc(head,hair,.021,[[s*.087,.157,.455],[s*.18,.183,.41],[s*.285,.15,.365]]));
  }

  function arm(side) {
    const shoulder = v(side*.805,-.068,0);
    oval(scene,shirt,shoulder.toArray(),[.218,.218,.224]);
    const sleeve = link(scene,shirt,.218,.201);
    const cuff = link(scene,trim,.204,.203);
    const upper = link(scene,skin,.163,.133);
    const joint = oval(scene,skin,[0,0,0],[.135,.135,.135]);
    const lower = link(scene,skin,.138,.086);
    const hand = new T.Group();
    scene.add(hand);
    oval(hand,skin,[0,.025,0],[.092,.124,.082]);
    oval(hand,skin,[0,.187,0],[.171,.215,.085]);
    // Four independently jointed fingers plus an opposable thumb.
    const digits = [0,1,2,3,4].map(i => {
      const r = [.049,.042,.043,.04,.035][i];
      return [1,.93,.84].map(scale=>{
        const bone = link(hand,skin,r*scale,r*scale*.93);
        const tip = oval(hand,skin,[0,0,0],[r*scale*.94,r*scale*.94,r*scale*.94]);
        return (a,b) => { bone(a,b); tip.position.copy(b); };
      });
    });
    return (start,end,t,gloss,activity) => {
      const wrist = v(...start[0]).lerp(v(...end[0]),t);
      if (side === 1) wrist.x *= -1;
      const bend = elbow(shoulder,wrist,side);
      sleeve(shoulder,shoulder.clone().lerp(bend,.63));
      cuff(shoulder.clone().lerp(bend,.59),shoulder.clone().lerp(bend,.64));
      upper(shoulder.clone().lerp(bend,.6),bend);
      joint.position.copy(bend);
      lower(bend,wrist);
      hand.position.copy(wrist);
      hand.quaternion.copy(orientation(start)).slerp(orientation(end),t);
      hand.scale.x = -side;
      const curl = T.MathUtils.lerp(start[3],end[3],t);
      const thumb = T.MathUtils.lerp(start[4],end[4],t);
      digits.forEach((bones,i)=>{
        const straight = (gloss==='YOU' && i===1) || (gloss==='FEVER' && i===4);
        const flex = straight ? curl*(1-activity) : curl;
        let p = i===0 ? v(.083,.103,.035) : v((2.5-i)*.081,i===4?.262:.293,0);
        let angle = 0;
        bones.forEach((draw,j)=>{
          angle += flex*[1.25,1.55,1.06][j];
          const length = [.114,.108,.117,.108,.087][i]*[1,.74,.66][j];
          const direction = i===0 ? v(.64*thumb,1-.59*thumb,.24+curl*.28) :
            v((2.5-i)*.105*thumb,Math.cos(angle),Math.sin(angle));
          const next = p.clone().addScaledVector(direction.normalize(),length);
          draw(p,next);
          p = next;
        });
      });
    };
  }
  const right = arm(-1), left = arm(1);
  // Reflect the resting hand across the sagittal plane.
  const [neutral] = sample(null,0);
  const mirrored = [[...neutral[0]],[-neutral[1][0],...neutral[1].slice(1)],...neutral.slice(2)];
  left(mirrored,mirrored,0,null,0);
  return (gloss=null, t=0, question=false) => {
    const activity = Math.min(1, t*4, (1-t)*4);
    right(...sample(gloss,t),gloss,activity);
    const pain = gloss==='PAIN' || gloss==='FEVER';
    for (const [i,brow] of brows.entries()) {
      brow.position.y = (question ? .055 : pain ? -.018 : 0)*activity;
      brow.rotation.z = (i ? -1 : 1)*(pain ? .092 : 0)*activity;
    }
    mouth.scale.y = 1-(pain ? .12 : 0)*activity;
    head.rotation.z = (gloss==='HEAD' ? .045 : pain ? -.05 : 0)*activity;
    head.rotation.x = (question ? .08 : 0)*activity;
    renderer.render(scene,camera);
  };
}
