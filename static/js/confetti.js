/* ═══════════════════════════════════════════════════════════
   TASK SCHEDULER — confetti.js
   Lightweight canvas-based confetti burst. No external deps.
═══════════════════════════════════════════════════════════ */

(function () {
  const canvas  = document.getElementById('confetti-canvas');
  const ctx     = canvas.getContext('2d');
  let   particles = [];
  let   animId    = null;

  const COLORS = ['#E5006A','#FF4D90','#E8A040','#FFD060','#C97080','#FF80B0','#B3004F','#FF758F'];

  function resize() {
    canvas.width  = window.innerWidth;
    canvas.height = window.innerHeight;
  }
  window.addEventListener('resize', resize);
  resize();

  // ── Particle class ──────────────────────────────────────
  function Particle(x, y) {
    this.x    = x;
    this.y    = y;
    this.vx   = (Math.random() - 0.5) * 8;
    this.vy   = (Math.random() - 1.5) * 7;
    this.size = Math.random() * 7 + 3;
    this.color= COLORS[Math.floor(Math.random() * COLORS.length)];
    this.alpha= 1;
    this.decay= Math.random() * 0.015 + 0.012;
    this.shape= Math.random() > 0.5 ? 'rect' : 'circle';
    this.spin = Math.random() * 0.2 - 0.1;
    this.angle= Math.random() * Math.PI * 2;
    this.gravity = 0.22;
  }

  Particle.prototype.update = function () {
    this.vx   *= 0.97;
    this.vy   += this.gravity;
    this.x    += this.vx;
    this.y    += this.vy;
    this.angle += this.spin;
    this.alpha -= this.decay;
  };

  Particle.prototype.draw = function () {
    ctx.save();
    ctx.globalAlpha = Math.max(0, this.alpha);
    ctx.fillStyle   = this.color;
    ctx.translate(this.x, this.y);
    ctx.rotate(this.angle);
    if (this.shape === 'rect') {
      ctx.fillRect(-this.size / 2, -this.size / 2, this.size, this.size * 0.6);
    } else {
      ctx.beginPath();
      ctx.arc(0, 0, this.size / 2, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  };

  // ── Animation loop ──────────────────────────────────────
  function loop() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    particles = particles.filter(p => p.alpha > 0);
    particles.forEach(p => { p.update(); p.draw(); });
    if (particles.length > 0) {
      animId = requestAnimationFrame(loop);
    } else {
      animId = null;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
  }

  // ── Public API ──────────────────────────────────────────
  /**
   * Launch confetti burst from (x, y) with `count` particles.
   * If x/y are omitted, burst from screen centre.
   */
  window.launchConfetti = function (x, y, count) {
    x     = x     || canvas.width  / 2;
    y     = y     || canvas.height / 3;
    count = count || 60;
    for (let i = 0; i < count; i++) {
      particles.push(new Particle(x, y));
    }
    if (!animId) {
      animId = requestAnimationFrame(loop);
    }
  };

  /** Full-screen celebration burst (all-done screen). */
  window.triggerConfetti = function () {
    launchConfetti(canvas.width * 0.25, canvas.height * 0.35, 60);
    launchConfetti(canvas.width * 0.75, canvas.height * 0.35, 60);
    setTimeout(() => launchConfetti(canvas.width * 0.5, canvas.height * 0.2, 40), 250);
  };
})();
