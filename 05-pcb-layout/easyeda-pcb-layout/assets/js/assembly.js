/* The native OBJ is an assembly without per-reference groups. Keep it at its exported pose. */
(function (LP) {
  'use strict';

  function matches(app) {
    const data = app.assembly;
    return !!data && data.source === app.p.source &&
      app.p.parts.length === Object.keys(data.poses).length &&
      app.p.parts.every(part => {
        const original = data.poses[part.ref];
        return original && part.placed && ['x','y','rot','side'].every(k => part.placed[k] === original[k]);
      });
  }

  function create(renderer, data) {
    const T = renderer.T, group = new T.Group();
    const positions = new Float32Array(data.vertices.length);
    const normals = new Float32Array(data.normals.length);
    for (let i=0;i<positions.length;i+=3) {
      positions[i] = data.vertices[i]-renderer.cx;
      positions[i+1] = data.vertices[i+2]+renderer.thick;
      positions[i+2] = renderer.cy-data.vertices[i+1];
      normals[i] = data.normals[i];
      normals[i+1] = data.normals[i+2];
      normals[i+2] = -data.normals[i+1];
    }
    const vertices = new T.BufferAttribute(positions,3), lighting = new T.BufferAttribute(normals,3);
    for (const surface of data.groups) {
      const geo = new T.BufferGeometry();
      geo.setAttribute('position',vertices);
      geo.setAttribute('normal',lighting);
      geo.setIndex(surface.indices);
      const color = new T.Color().setRGB(...surface.color);
      const mat = new T.MeshStandardMaterial({color, roughness:.62, metalness:.10,
        opacity:surface.opacity, transparent:surface.opacity<.999, depthWrite:surface.opacity>=.999, side:T.DoubleSide});
      const mesh = new T.Mesh(geo,mat);
      mesh.name=surface.name; mesh.castShadow=true; mesh.receiveShadow=true;
      group.add(mesh);
    }
    group.name = '原生装配';
    return group;
  }
  LP.assembly = {matches,create};
})(globalThis.LP = globalThis.LP || {});
