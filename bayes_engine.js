// bayes_engine.js — Байесовский навигатор резонанса и «Мостов знаний» (mx-tape)
const MXBayes = {
  state: {
    mxId: 'MX-' + Math.random().toString(36).substring(2, 8).toUpperCase(),
    xp: 0,
    level: 1,
    contours: { social: 40, behavior: 50, psycho: 45, intellect: 50 },
    markers: { ufa: 0.75, school_1: 0.50, lit_avantgarde: 0.60, tech_arch: 0.55 },
    sparkTier: 2,
    dwellLog: {}
  },

  updateHypothesis(marker, likelihood, falseAlarm = 0.25) {
    const prior = this.state.markers[marker] !== undefined ? this.state.markers[marker] : 0.5;
    const num = likelihood * prior;
    const den = num + falseAlarm * (1 - prior);
    const posterior = den > 0 ? +(num / den).toFixed(3) : prior;
    this.state.markers[marker] = posterior;
    return posterior;
  },

  recordDwell(cardId, seconds, topic, textComplexity = 0.7) {
    this.state.dwellLog[cardId] = (this.state.dwellLog[cardId] || 0) + seconds;
    if (seconds >= 3.5) {
      this.state.xp += Math.min(25, Math.round(seconds * 2));
      this.state.contours.behavior = Math.min(100, this.state.contours.behavior + 4);
      if (textComplexity >= 0.75) {
        this.state.contours.intellect = Math.min(100, this.state.contours.intellect + 5);
      }
      if (topic) {
        this.updateHypothesis(topic, 0.92, 0.20);
        this.state.contours.social = Math.min(100, this.state.contours.social + 3);
      }
      this.state.level = Math.min(4, Math.floor(this.state.xp / 25) + 1);
    }
  },

  calibrateSparkTier(sparkPrice, opened) {
    if (opened && sparkPrice >= 100) {
      this.state.sparkTier = Math.min(5, this.state.sparkTier + 1);
    } else if (!opened && sparkPrice >= 50) {
      this.state.sparkTier = Math.max(1, this.state.sparkTier - 1);
    }
    return this.state.sparkTier;
  },

  calcEventResonance(mentionsPerHour, avgDwellSec, topicMarker) {
    const cIntellect = this.state.markers[topicMarker] || 0.5;
    const velocity = Math.min(5.0, mentionsPerHour * 0.4);
    const dwellFactor = Math.min(3.0, avgDwellSec / 3.5);
    const score = +(velocity * dwellFactor * cIntellect * 2.5).toFixed(2);
    return {
      score,
      triggered: score >= 2.5,
      matchPct: Math.round(cIntellect * 100)
    };
  },

  filterByComfortTier(cards) {
    const maxSparks = [0, 10, 50, 150, 500, 5000][this.state.sparkTier] || 50;
    return cards.filter(c => !c.sparks || c.sparks <= maxSparks);
  },

  save() {
    try {
      localStorage.setItem('mx_tape_bayes', JSON.stringify(this.state));
    } catch (e) {}
  },

  load() {
    try {
      const saved = JSON.parse(localStorage.getItem('mx_tape_bayes') || 'null');
      if (saved && saved.mxId) Object.assign(this.state, saved);
    } catch (e) {}
  }
};
MXBayes.load();



