/* ═══════════════════════════════════════════════════════════
   TASK SCHEDULER — main.js
   Shared interactions: complete, undo, toast, shake, modal
═══════════════════════════════════════════════════════════ */

// ── Toast ──────────────────────────────────────────────────
function showToast(message, type = 'success') {
  const toast = document.getElementById('toast');
  if (!toast) return;
  toast.textContent = message;
  toast.className   = `toast toast-${type} toast-show`;
  clearTimeout(toast._hideTimer);
  toast._hideTimer = setTimeout(() => {
    toast.classList.remove('toast-show');
  }, 3000);
}

// ── Shake a field ──────────────────────────────────────────
function shakeElement(el) {
  el.classList.remove('shake');
  // Force reflow to restart animation
  void el.offsetWidth;
  el.classList.add('shake');
  el.addEventListener('animationend', () => el.classList.remove('shake'), { once: true });
}

// ── Update XP bar (home page) ─────────────────────────────
function updateXP(completedTasks, totalTasks) {
  const bar     = document.getElementById('xp-bar');
  const label   = document.getElementById('xp-percent');
  if (!bar) return;
  const pct = totalTasks > 0 ? Math.round((completedTasks / totalTasks) * 100) : 0;
  bar.style.width = pct + '%';
  bar.classList.add('xp-pulse');
  bar.addEventListener('animationend', () => bar.classList.remove('xp-pulse'), { once: true });
  if (label) label.textContent = pct + '% XP';
}

// ── Update estimated time display ─────────────────────────
function updateTimeRemaining(timeLabel) {
  const el = document.getElementById('time-remaining');
  if (!el) return;
  if (timeLabel) {
    el.textContent = timeLabel + ' of work left today';
    el.style.display = '';
  } else {
    el.style.display = 'none';
  }
}

// ── Complete task ──────────────────────────────────────────
async function completeTask(taskId, btn) {
  // Prevent double-click
  if (btn) {
    btn.disabled = true;
    btn.textContent = '...';
  }

  let data;
  try {
    const res = await fetch(`/complete/${taskId}`, { method: 'POST' });
    data = await res.json();
  } catch {
    showToast('Network error. Please try again.', 'error');
    if (btn) { btn.disabled = false; btn.textContent = '✓ Done'; }
    return;
  }

  // Handle global completion
  if (data.all_done) {
    triggerConfetti();
    setTimeout(() => { window.location.href = '/'; }, 1200);
    return;
  }

  // Animate card out
  const card = document.getElementById('task-card-' + taskId);
  if (card) {
    triggerSparkle(card);
    card.classList.add('card-fade-out');
    card.addEventListener('animationend', () => card.remove(), { once: true });
  }

  // Update XP
  if (typeof STATE !== 'undefined') {
    STATE.completedTasks++;
    updateXP(STATE.completedTasks, STATE.totalTasks);
  }

  // Update streak + level display
  updateStreakDisplay(data);

  // Refresh undo button state (it's now enabled)
  refreshUndoButton(true);

  if (data.day_complete) {
    // Show "Day Complete!" banner then reload for next day
    const banner = document.getElementById('day-complete-banner');
    if (banner) {
      banner.style.display = 'block';
    }
    triggerConfetti();
    setTimeout(() => { window.location.href = '/'; }, 2000);
  } else {
    // Update estimated time in-place
    updateTimeRemaining(data.time_label || '');
    showToast('Task complete! 🎉', 'success');
  }
}

// ── Undo last completion ───────────────────────────────────
async function undoLastCompletion(btn) {
  if (btn && btn.disabled) return;

  let data;
  try {
    const res = await fetch('/undo', { method: 'POST' });
    if (res.status === 400) {
      showToast('Nothing to undo.', 'error');
      refreshUndoButton(false);
      return;
    }
    data = await res.json();
  } catch {
    showToast('Network error.', 'error');
    return;
  }

  if (data.error) {
    showToast(data.error, 'error');
    refreshUndoButton(false);
    return;
  }

  // Disable undo button (only one level)
  refreshUndoButton(false);
  showToast('Task restored! ↩', 'success');

  // If on home page and the restored task belongs to today, re-inject card
  const grid = document.getElementById('task-grid');
  if (grid && data.task) {
    const task = data.task;
    // Only show if it's today's task (STATE may be undefined on update page)
    const today = (typeof STATE !== 'undefined') ? STATE.currentDay : null;
    if (today === null || task.scheduled_day === today) {
      const existingCard = document.getElementById('task-card-' + task.id);
      if (!existingCard) {
        const card = buildTaskCard(task);
        grid.insertAdjacentHTML('afterbegin', card);
        const newCard = document.getElementById('task-card-' + task.id);
        if (newCard) {
          newCard.classList.add('card-restore', 'card-green-flash');
        }
      }
      // Update XP
      if (typeof STATE !== 'undefined') {
        STATE.completedTasks = Math.max(0, STATE.completedTasks - 1);
        updateXP(STATE.completedTasks, STATE.totalTasks);
      }
    }
    updateTimeRemaining(data.time_label || '');
  }
}

function buildTaskCard(task) {
  const priCap = task.priority.charAt(0).toUpperCase() + task.priority.slice(1);
  return `
    <div class="task-card animate-fade-up" id="task-card-${task.id}"
         data-id="${task.id}" data-priority="${task.priority}">
      <span class="priority-badge badge-${task.priority}">${priCap}</span>
      <div class="task-card-body">
        <h3 class="task-name">${escapeHtml(task.task_name)}</h3>
        <div class="task-meta">
          <span class="task-time">⏱ ${task.estimated_time}</span>
        </div>
      </div>
      <button class="btn-complete" onclick="completeTask(${task.id}, this)">✓ Done</button>
    </div>`;
}

function escapeHtml(str) {
  return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
            .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

// ── Undo button DOM update ─────────────────────────────────
function refreshUndoButton(enabled) {
  const btn = document.getElementById('undo-btn');
  if (!btn) return;
  btn.disabled = !enabled;
  btn.className = 'btn-undo ' + (enabled ? 'undo-on' : 'undo-off');
}

// ── Sparkle burst at card position ────────────────────────
function triggerSparkle(card) {
  if (typeof launchConfetti !== 'function') return;
  const rect = card.getBoundingClientRect();
  const cx   = rect.left + rect.width  / 2;
  const cy   = rect.top  + rect.height / 2;
  launchConfetti(cx, cy, 30);
}

// ── Ember particles (Inferno Ascent) ──────────────────────
function spawnEmbers(sourceEl, count) {
  if (!sourceEl) return;
  const rect = sourceEl.getBoundingClientRect();
  for (let i = 0; i < count; i++) {
    const ember = document.createElement('div');
    ember.className = 'ember-particle';
    const x = rect.left + 10 + Math.random() * (rect.width - 20);
    const y = rect.top  + rect.height * 0.4;
    const drift = ((Math.random() - .5) * 36).toFixed(1) + 'px';
    const dur   = (.75 + Math.random() * .65).toFixed(2) + 's';
    ember.style.cssText =
      `left:${x}px; top:${y}px; --drift:${drift}; --dur:${dur};` +
      `animation-delay:${(Math.random() * .35).toFixed(2)}s;`;
    document.body.appendChild(ember);
    ember.addEventListener('animationend', () => ember.remove(), { once: true });
  }
}

// ── Update streak badge + level display ───────────────────
function updateStreakDisplay(data) {
  const badge      = document.getElementById('streak-badge');
  const countEl    = document.getElementById('streak-count');
  const labelEl    = document.getElementById('streak-label-text');
  const fireEl     = document.getElementById('streak-fire-emoji');
  const levelNumEl = document.getElementById('level-num');
  const levelNmEl  = document.getElementById('level-name');
  const xpBarEl    = document.getElementById('level-xp-bar');
  const xpLabelEl  = document.getElementById('level-xp-label');

  const streak = data.streak ?? 0;

  // Streak badge
  if (badge) {
    const fireLevel = streak >= 14 ? 'inferno'
                    : streak >= 7  ? 'high'
                    : streak >= 3  ? 'med'
                    : streak >= 1  ? 'low'
                    : 'none';
    badge.dataset.fire   = fireLevel;
    badge.dataset.streak = streak;
  }
  if (countEl) countEl.textContent = streak;
  if (labelEl) labelEl.textContent = streak >= 7 ? 'ON FIRE' : 'DAY STREAK';
  if (fireEl)  fireEl.textContent  = streak > 0 ? '🔥' : '—';

  // Ember burst from badge
  if (streak > 0 && badge) {
    spawnEmbers(badge, Math.min(3 + streak, 12));
  }

  // Level display
  if (levelNumEl && data.level !== undefined) levelNumEl.textContent  = data.level;
  if (levelNmEl  && data.level_name)          levelNmEl.textContent   = data.level_name;
  if (xpBarEl    && data.xp_percent_lvl !== undefined) {
    xpBarEl.style.width = data.xp_percent_lvl + '%';
    xpBarEl.classList.add('level-xp-pulse');
    xpBarEl.addEventListener('animationend', () => xpBarEl.classList.remove('level-xp-pulse'), { once: true });
  }
  if (xpLabelEl  && data.xp_in_level !== undefined) {
    xpLabelEl.textContent = `${data.xp_in_level}/${data.xp_to_next} XP`;
  }

  // Update STATE for future interactions
  if (typeof STATE !== 'undefined') {
    STATE.streak    = streak;
    STATE.level     = data.level     ?? STATE.level;
    STATE.levelName = data.level_name ?? STATE.levelName;
  }

  // Level-up banner
  if (data.level_up) {
    showLevelUp(data.level, data.level_name);
  }
}

// ── Level-up celebration banner ────────────────────────────
function showLevelUp(newLevel, levelName) {
  const banner = document.getElementById('level-up-banner');
  if (!banner) return;
  banner.textContent = `🔥 LEVEL UP! → LVL ${newLevel} ${levelName} 🔥`;
  banner.style.display = 'block';
  // Restart animation
  banner.style.animation = 'none';
  void banner.offsetWidth;
  banner.style.animation = '';
  triggerConfetti();
  setTimeout(() => { banner.style.display = 'none'; }, 4000);
}
