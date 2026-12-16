// media_compressor.js — Клиентское сжатие медиа и роевой кэш «Призраков» (mx-tape)
const MXMedia = {
  maxWidth: 1280,
  webpQuality: 0.82,

  async compressPhoto(file) {
    return new Promise((resolve, reject) => {
      if (!file || !file.type.startsWith('image/')) {
        reject(new Error('Ожидается файл изображения'));
        return;
      }
      const reader = new FileReader();
      reader.onload = (e) => {
        const img = new Image();
        img.onload = () => {
          let w = img.width;
          let h = img.height;
          if (w > this.maxWidth) {
            h = Math.round((h * this.maxWidth) / w);
            w = this.maxWidth;
          }
          const canvas = document.createElement('canvas');
          canvas.width = w;
          canvas.height = h;
          const ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, w, h);
          const dataUrl = canvas.toDataURL('image/webp', this.webpQuality);
          const sizeKb = Math.round((dataUrl.length * 3) / 4 / 1024);
          resolve({
            dataUrl,
            width: w,
            height: h,
            sizeKb,
            origKb: Math.round(file.size / 1024)
          });
        };
        img.onerror = reject;
        img.src = e.target.result;
      };
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
  },

  async createPhantomSnapshot(file, metaTitle) {
    const full = await this.compressPhoto(file);
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        const w = 420;
        const h = Math.round((img.height * w) / img.width);
        const canvas = document.createElement('canvas');
        canvas.width = w;
        canvas.height = h;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, w, h);
        const phantomUrl = canvas.toDataURL('image/webp', 0.45);
        const phantomKb = Math.round((phantomUrl.length * 3) / 4 / 1024);
        const record = {
          id: 'ph_' + Date.now(),
          title: metaTitle || 'Локация автора',
          fullUrl: full.dataUrl,
          fullKb: full.sizeKb,
          phantomUrl,
          phantomKb,
          createdAt: new Date().toISOString()
        };
        this.saveToVault(record);
        resolve(record);
      };
      img.src = full.dataUrl;
    });
  },

  saveToVault(record) {
    try {
      const raw = localStorage.getItem('mx_tape_vault') || '[]';
      const list = JSON.parse(raw);
      list.unshift(record);
      localStorage.setItem('mx_tape_vault', JSON.stringify(list.slice(0, 30)));
    } catch (e) {
      console.warn('Локальный сейф заполнен:', e);
    }
  },

  getVault() {
    try {
      return JSON.parse(localStorage.getItem('mx_tape_vault') || '[]');
    } catch (e) {
      return [];
    }
  }
};

