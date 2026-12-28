// SPDX-License-Identifier: GPL-3.0-or-later
// Analytic reimplementation of the synthetic mask in examples/make_demo.py.
'use strict';
(() => {
  const $ = (selector) => document.querySelector(selector);
  const $all = (selector) => Array.from(document.querySelectorAll(selector));
  const stage = $('.stage'),
    canvas = $('canvas');
  const ranges = $all('input');
  const vertex = `#version 300 es
  precision highp float;
  uniform vec4 pose;
  uniform vec3 band;
  out vec3 rest;
  out vec3 point;
  float g(float p,float c,float w){float u=(p-c)/w;return exp(-u*u);}
  vec3 drift(vec3 p){
    float x=p.x,y=p.y,z=p.z, s=band.y;
    float gate=clamp((-y-.05)/.45,0.,1.);
    float more=1.-.72*clamp(.45+s*x*.8,0.,1.);
    vec3 eyes=vec3(-s*y*.22,s*x*.16,0.)*g(z,.17,.44)*more;
    vec3 mouth=vec3(s*.11,.08*s*x,0.)*g(z,-.38,.22);
    vec3 jaw=vec3(0.,z,-y)*.14*band.z;
    return gate*((eyes+mouth)*band.x+jaw);
  }
  const int segments=144;
  void main(){
    int corner=int[6](0,1,2,2,1,3)[gl_VertexID%6];
    int cell=gl_VertexID/6;
    float a=float(cell%segments+corner%2)*(6.2831853/float(segments));
    float v=float(cell/segments+corner/2)*(3.14159265/92.);
    float z=cos(v),x=sin(v)*sin(a)*(.93+.12*z),y=-sin(v)*cos(a)*.87;
    if(y<0.)y-=.14*g(x,0.,.17)*g(z,-.09,.19);
    z*=1.23;
    rest=vec3(x,y,z);
    vec3 blink=rest;
    if(y<-.28)blink.z-=(z-.17)*.88*g(z,.17,.27)*g(abs(x),.37,.42);
    vec3 p=mix(rest,blink,pose.z)+pose.w*mix(drift(rest),drift(blink),pose.z);
    float c=cos(pose.x),s=sin(pose.x),b=cos(pose.y),e=sin(pose.y);
    float h=p.x*s-p.y*c;
    point=vec3(p.x*c+p.y*s,p.z*b-h*e,p.z*e+h*b);
    gl_Position=vec4(point.x*.67,point.y*.625,-point.z*.48,1.);
  }`;
  const fragment = `#version 300 es
  precision highp float;
  in vec3 rest;
  in vec3 point;
  out vec4 col;
  float fill(float distance){
    float a=max(fwidth(distance)*.55,.0006);
    return 1.-smoothstep(-a,a,distance);
  }
  void main(){
    vec3 n=normalize(cross(dFdx(point),dFdy(point)));
    vec3 soft=normalize(point*vec3(1.17,1.0,1.33));
    n=normalize(mix(n,soft,.8));
    float u=abs(rest.x),z=rest.z;
    vec3 jade=vec3(.11,.76,.65),ink=vec3(.067,.104,.16),gold=vec3(1.,.39,.19);
    vec3 m=vec3(1.,.92,.80);
    if(rest.y<-.05){
      float eye=length((vec2(u,z-(u-.37)*.17)-vec2(.37,.17))/vec2(.24,.12));
      m=mix(m,ink,fill(eye-1.08));
      m=mix(m,vec3(1.,.98,.91),fill(eye-.79));
      m=mix(m,jade*vec3(.9,.8,.84),fill(max(eye-.81,length(vec2(u-.37,z-.17))-.112)));
      m=mix(m,ink,fill(length(vec2(u-.37,z-.17))-.071));
      m=mix(m,vec3(1.),fill(length(vec2(u-.405,z-.213))-.036));
      float brow=fill(max(abs(z-.418+.68*(u-.46)*(u-.46))-.025+.075*abs(u-.36),abs(u-.395)-.215));
      float smile=fill(max(abs(z+.426-.64*u*u)-.021,u-.29));
      m=mix(m,ink,max(brow,smile));
      float cheek=fill(max(abs(z+.115-(u-.57)*.45)-.024,abs(u-.665)-.105));
      cheek=max(cheek,fill(max(abs(z+.182-(u-.57)*.45)-.008,abs(u-.665)-.07)));
      m=mix(m,gold,max(cheek,fill(max(u-.095,abs(z+.102)-.024))));
    }
    m=mix(m,ink,max(fill(.77-z),fill(.14-rest.y)));
    m=mix(m,jade,max(fill(abs(z-.777)-.028),fill(abs(rest.y-.123)-.023)));
    if(rest.y<-.15){
      float inlay=abs(rest.x)*1.42+abs(z-.758)*.72;
      m=mix(m,ink,fill(inlay-.148));
      m=mix(m,vec3(1.,.72,.34),fill(inlay-.094));
      m=mix(m,jade*.48,fill(inlay-.056));
      m=mix(m,ink,fill(max(abs(z+.905+u*.45)-.006,u-.30)));
      m=mix(m,gold,fill(abs(z+.861)+u*.82-.047));
    }
    float key=dot(n,normalize(vec3(-.48,.76,.9)));
    float light=.68+.15*smoothstep(.03,.20,key)+.18*max(0.,key);
    m=mix(m,m*vec3(.81,.86,1.03),1.-smoothstep(.02,.18,key));
    vec3 edge=.36*pow(max(0.,1.-abs(n.z)),3.)*jade;
    float sheen=.14*pow(max(0.,dot(n,normalize(vec3(-.4,.53,1.)))),22.);
    col=vec4(m*light+edge+sheen,1.);
  }`;
  function renderer() {
    const gl = canvas.getContext('webgl2', {
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: true,
    });
    if (!gl) return null;
    const program = gl.createProgram();
    for (const [type, code] of [
      [gl.VERTEX_SHADER, vertex],
      [gl.FRAGMENT_SHADER, fragment],
    ]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, code);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    const loc = gl.getUniformLocation(program, 'pose'),
      w = gl.getUniformLocation(program, 'band');
    return (yaw, pitch, blink, values) => {
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.uniform3f(
        w,
        values.L45 + values.R45 + 0.22 * (values.L70 + values.R70),
        yaw >= 0 ? 1 : -1,
        values.Up - values.Down
      );
      for (const j of [0, 1]) {
        gl.viewport((j * canvas.width) / 2, 0, canvas.width / 2, canvas.height);
        gl.uniform4f(loc, (yaw * Math.PI) / 180, (pitch * Math.PI) / 180, blink, j);
        gl.drawArrays(gl.TRIANGLES, 0, 144 * 92 * 6);
      }
    };
  }
  let draw = null;
  try {
    draw = renderer();
  } catch (err) {
    console.warn(err);
  }
  if (!draw) {
    $('#warning').hidden = false;
    canvas.hidden = true;
    canvas.style.display = 'none';
    $('.labels').hidden = true;
    $('.labels').style.display = 'none';
    $('.note').hidden = true;
    $('hr').hidden = true;
  }
  const bars = ViewForm.bands.map((name) => {
    const el = document.createElement('div');
    el.innerHTML = name + '<b></b><meter max="1" aria-label="' + name + '"></meter>';
    $('#bars').append(el);
    return el;
  });
  function update() {
    const [yaw, pitch, strength, blink] = ranges.map((x) => Number(x.value));
    const values = ViewForm.weights(yaw, pitch, {}, { Strength: strength / 100 });
    $all('output').forEach((el, i) => (el.value = ranges[i].value + (i < 2 ? '°' : '%')));
    ViewForm.bands.forEach((name, i) => {
      const v = values[name];
      bars[i].querySelector('meter').value = v;
      bars[i].querySelector('b').textContent = v.toFixed(2);
    });
    if (draw) draw(yaw, pitch, blink / 100, values);
  }
  let playing = false,
    request = 0,
    blinkId = 0;
  const language = $('#language');
  const translations = $all('[data-en]').map((el) => [el, el.textContent.trim()]);
  function playLabel() {
    if (document.documentElement.lang === 'en') return playing ? 'Pause' : 'Orbit';
    return playing ? '暂停' : '慢转';
  }
  function setLanguage(english) {
    document.documentElement.lang = english ? 'en' : 'zh-Hans';
    language.lang = english ? 'zh-Hans' : 'en';
    language.textContent = english ? '中文' : 'English';
    for (const [el, chinese] of translations) el.textContent = english ? el.dataset.en : chinese;
    stage.setAttribute('aria-label', english ? 'Drag or use arrow keys to orbit' : '横向拖动或方向键调整镜头');
    canvas.setAttribute('aria-label', english ? 'Base and corrected masks at the same angle' : '同角度的原形与视角修形对照');
    $('footer a').href = english ? '../ViewForm/README.md' : '../ViewForm/docs/Guide.md';
    $('#play').textContent = playLabel();
  }
  language.onclick = () => setLanguage(document.documentElement.lang !== 'en');
  setLanguage(!navigator.language.toLowerCase().startsWith('zh'));

  function stop() {
    playing = false;
    cancelAnimationFrame(request);
    $('#play').setAttribute('aria-pressed', 'false');
    $('#play').textContent = playLabel();
  }
  function stopBoth() {
    stop();
    cancelAnimationFrame(blinkId);
  }
  $('#play').onclick = () => {
    if (playing) {
      stop();
      return;
    }
    playing = true;
    $('#play').textContent = playLabel();
    $('#play').setAttribute('aria-pressed', 'true');
    const phase = Math.asin(Math.max(-1, Math.min(1, +$('#yaw').value / 94)));
    const t = performance.now();
    function tick(now) {
      if (!playing) return;
      $('#yaw').value = Math.round(94 * Math.sin((now - t) / 2450 + phase));
      update();
      request = requestAnimationFrame(tick);
    }
    request = requestAnimationFrame(tick);
  };
  $('#reset').onclick = () => {
    stopBoth();
    ranges.forEach((b) => (b.value = b.defaultValue));
    update();
  };
  $('#close').onclick = () => {
    cancelAnimationFrame(blinkId);
    const t = performance.now(),
      prev = $('#blink').value;
    function blink(now) {
      let v = (now - t) / 510;
      $('#blink').value = v < 1 ? Math.round(100 * Math.min(1, 1.22 * Math.sin(Math.PI * v))) : prev;
      update();
      if (v < 1) blinkId = requestAnimationFrame(blink);
    }
    blinkId = requestAnimationFrame(blink);
  };
  ranges.forEach(
    (e) =>
      (e.oninput = () => {
        stopBoth();
        update();
      })
  );
  stage.onkeydown = (e) => {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
    e.preventDefault();
    stopBoth();
    const r = ['ArrowLeft', 'ArrowRight'].includes(e.key) ? $('#yaw') : $('#pitch');
    r.value = Number(r.value) + (['ArrowUp', 'ArrowRight'].includes(e.key) ? 5 : -5);
    update();
  };
  stage.onpointerdown = (e) => {
    if (!e.isPrimary || e.button !== 0) return;
    stopBoth();
    stage.setPointerCapture(e.pointerId);
    const start = +$('#yaw').value,
      origin = e.clientX;
    stage.onpointermove = (a) => {
      if (a.pointerId === e.pointerId) {
        $('#yaw').value = Math.round(start + ((a.clientX - origin) * 240) / stage.clientWidth);
        update();
      }
    };
  };
  stage.onlostpointercapture = () => (stage.onpointermove = null);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stopBoth();
  });
  update();
})();
