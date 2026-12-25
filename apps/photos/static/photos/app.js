(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const API = document.body.dataset.api;
  const MAX_FILES = Number(document.body.dataset.max);
  const PARALLEL_UPLOADS = 3;
  // Vercel rejects request bodies over 4.5 MB, so larger photos are re-encoded first.
  const MAX_BYTES = 4 * 1024 * 1024;
  const MAX_PIXELS = 16_000_000; // Safari's canvas limit
  const NATIVE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];

  const frame = $('frame');
  const input = $('files');
  const grid = $('grid');
  const download = $('download');

  let items = [];
  let active = 0;
  let zipping = false;

  const plural = (n) => `${n} photo${n === 1 ? '' : 's'}`;
  const done = () => items.filter((i) => i.state === 'done');
  const selected = () => done().filter((i) => i.check.checked);

  function notify(message) {
    $('notice').textContent = message || '';
    $('notice').hidden = !message;
  }

  /* ---- Adding photos ---- */

  function addFiles(list) {
    const files = [...list];
    if (!files.length) return;
    notify('');
    if (files.length > MAX_FILES) {
      notify(`That's ${files.length} photos. Add up to ${MAX_FILES} at a time.`);
      return;
    }
    const added = files.map(createItem);
    items = [...added, ...items];
    grid.prepend(...added.map((i) => i.el));
    refresh();
    pump();
  }

  function createItem(file) {
    const el = $('tile').content.firstElementChild.cloneNode(true);
    const item = {
      file, el, state: 'waiting', id: null, url: '',
      check: el.querySelector('.tile-check'),
      img: el.querySelector('img'),
      label: el.querySelector('.tile-state'),
      action: el.querySelector('.tile-action'),
      preview: URL.createObjectURL(file),
    };
    item.img.src = item.preview;
    item.img.onerror = () => { item.img.hidden = true; };
    item.label.textContent = 'Waiting';
    el.querySelector('.tile-name').textContent = file.name;
    item.check.setAttribute('aria-label', `Select ${file.name}`);
    item.check.addEventListener('change', refresh);
    item.action.addEventListener('click', () => (item.state === 'done' ? saveOne(item) : retry(item)));
    return item;
  }

  function retry(item) {
    item.state = 'waiting';
    item.label.textContent = 'Waiting';
    item.action.hidden = true;
    item.el.classList.remove('is-failed');
    refresh();
    pump();
  }

  /* ---- Uploading, a few at a time ---- */

  function pump() {
    while (active < PARALLEL_UPLOADS) {
      const item = items.find((i) => i.state === 'waiting');
      if (!item) return;
      active += 1;
      item.state = 'working';
      process(item).finally(() => {
        active -= 1;
        refresh();
        pump();
      });
    }
  }

  async function process(item) {
    try {
      item.label.textContent = 'Preparing';
      const body = new FormData();
      body.append('images', await shrink(item.file), item.file.name);
      const photo = await upload(body, (pct) => {
        item.label.textContent = pct < 100 ? `Uploading ${pct}%` : 'Adding logo';
      });
      item.id = photo.id;
      item.url = photo.watermarked_url;
      item.state = 'done';
      item.img.hidden = false;
      item.img.src = item.url;
      item.img.alt = `${item.file.name} with the logo added`;
      item.img.addEventListener('load', () => URL.revokeObjectURL(item.preview), { once: true });
      item.check.disabled = false;
      item.check.checked = true;
      item.action.textContent = 'Download';
      item.action.setAttribute('aria-label', `Download ${item.file.name}`);
      item.el.classList.add('is-done');
    } catch (error) {
      item.state = 'failed';
      item.label.textContent = error.message;
      item.action.textContent = 'Try again';
      item.action.setAttribute('aria-label', `Try ${item.file.name} again`);
      item.el.classList.add('is-failed');
    }
    item.action.hidden = false;
  }

  function upload(body, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${API}upload/`);
      xhr.responseType = 'json';
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
      };
      xhr.onerror = () => reject(new Error('No connection. Check your internet and try again.'));
      xhr.onload = () => {
        const data = xhr.response?.data;
        if (data?.processed?.length) resolve(data.processed[0]);
        else reject(new Error(data?.errors?.[0]?.error || 'The upload failed. Try again.'));
      };
      xhr.send(body);
    });
  }

  async function shrink(file) {
    if (file.size <= MAX_BYTES && NATIVE_TYPES.includes(file.type)) return file;
    let bitmap;
    try {
      bitmap = await createImageBitmap(file);
    } catch {
      if (file.size <= MAX_BYTES) return file; // let the server try
      throw new Error("This file isn't a photo we can read. Try a JPG or PNG.");
    }
    let scale = Math.min(1, Math.sqrt(MAX_PIXELS / (bitmap.width * bitmap.height)));
    try {
      for (; scale > 0.1; scale *= 0.8) {
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(bitmap.width * scale);
        canvas.height = Math.round(bitmap.height * scale);
        const ctx = canvas.getContext('2d');
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        for (const quality of [0.92, 0.85]) {
          const blob = await new Promise((r) => canvas.toBlob(r, 'image/jpeg', quality));
          if (blob && blob.size <= MAX_BYTES) return blob;
        }
      }
    } finally {
      bitmap.close();
    }
    throw new Error('This photo is too large. Try a smaller version.');
  }

  /* ---- Downloading ---- */

  async function fetchPhoto(item) {
    // Fall back to our own server if the storage host can't be read directly.
    for (const url of [item.url, `${API}${item.id}/download/`]) {
      try {
        const response = await fetch(url);
        if (response.ok) return await response.blob();
      } catch { /* try the next address */ }
    }
    throw new Error(`Couldn't download ${item.file.name}. It may have expired, so add it again.`);
  }

  const jpegName = (name) => `${name.replace(/\.[^.]+$/, '') || 'photo'}.jpg`;

  function save(blob, name) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
  }

  async function saveOne(item) {
    notify('');
    item.action.disabled = true;
    try {
      save(await fetchPhoto(item), jpegName(item.file.name));
    } catch (error) {
      notify(error.message);
    } finally {
      item.action.disabled = false;
    }
  }

  async function saveSelected() {
    const picked = selected();
    if (picked.length === 1) return saveOne(picked[0]);
    notify('');
    zipping = true;
    try {
      const names = new Set();
      const entries = [];
      for (const [index, item] of picked.entries()) {
        download.textContent = `Preparing ${index + 1} of ${picked.length}`;
        download.disabled = true;
        const blob = await fetchPhoto(item);
        const base = jpegName(item.file.name);
        let name = base;
        for (let n = 2; names.has(name.toLowerCase()); n += 1) name = base.replace(/\.jpg$/, ` (${n}).jpg`);
        names.add(name.toLowerCase());
        entries.push({ name, data: new Uint8Array(await blob.arrayBuffer()) });
      }
      save(makeZip(entries), 'church_photos.zip');
    } catch (error) {
      notify(error.message);
    } finally {
      zipping = false;
      refresh();
    }
  }

  const CRC_TABLE = Uint32Array.from({ length: 256 }, (_, n) => {
    for (let k = 0; k < 8; k += 1) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
    return n;
  });

  function crc32(bytes) {
    let crc = 0xffffffff;
    for (let i = 0; i < bytes.length; i += 1) crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
    return (crc ^ 0xffffffff) >>> 0;
  }

  // Built in the browser because Vercel also caps response sizes.
  // JPEGs don't compress further, so files are stored as they are.
  function makeZip(entries) {
    const now = new Date();
    const time = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);
    const date = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
    const parts = [];
    const directory = [];
    let offset = 0;
    let directorySize = 0;

    for (const { name, data } of entries) {
      const encoded = new TextEncoder().encode(name);
      const common = new DataView(new ArrayBuffer(26));
      common.setUint16(0, 20, true); // version needed
      common.setUint16(2, 0x0800, true); // UTF-8 names
      common.setUint16(6, time, true);
      common.setUint16(8, date, true);
      common.setUint32(10, crc32(data), true);
      common.setUint32(14, data.length, true);
      common.setUint32(18, data.length, true);
      common.setUint16(22, encoded.length, true);

      parts.push(new Uint8Array([0x50, 0x4b, 3, 4]), common.buffer, encoded, data);

      const tail = new DataView(new ArrayBuffer(14));
      tail.setUint32(10, offset, true);
      directory.push(new Uint8Array([0x50, 0x4b, 1, 2, 20, 0]), common.buffer, tail.buffer, encoded);
      offset += 30 + encoded.length + data.length;
      directorySize += 46 + encoded.length;
    }

    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, entries.length, true);
    end.setUint16(10, entries.length, true);
    end.setUint32(12, directorySize, true);
    end.setUint32(16, offset, true);
    return new Blob([...parts, ...directory, end.buffer], { type: 'application/zip' });
  }

  /* ---- Keeping the page in step ---- */

  function refresh() {
    const has = items.length > 0;
    const ready = done().length;
    const failed = items.filter((i) => i.state === 'failed').length;
    const busy = items.length - ready - failed;
    const count = selected().length;

    frame.classList.toggle('is-compact', has);
    if (has) {
      $('frame-hint').textContent = 'Drop more photos here to add them.';
      $('choose').textContent = 'Add more photos';
    }
    $('results').hidden = !has;
    $('status').textContent = busy
      ? `Adding the logo: ${ready} of ${items.length} ready`
      : `${plural(ready)} ready${failed ? `, ${failed} failed` : `. Download them within ${document.body.dataset.keepMinutes} minutes.`}`;

    $('toggle-all').hidden = !ready;
    $('toggle-all').textContent = count === ready ? 'Clear selection' : 'Select all';

    $('bar').hidden = !ready;
    document.body.classList.toggle('has-bar', ready > 0);
    $('bar-count').textContent = `${count} selected`;
    if (!zipping) {
      download.disabled = !count;
      download.textContent = count ? `Download ${plural(count)}` : 'Download';
    }
  }

  $('choose').addEventListener('click', () => input.click());
  input.addEventListener('change', () => { addFiles(input.files); input.value = ''; });
  download.addEventListener('click', saveSelected);
  $('toggle-all').addEventListener('click', () => {
    const check = selected().length !== done().length;
    done().forEach((i) => { i.check.checked = check; });
    refresh();
  });

  // The whole window accepts drops, so a near miss doesn't open the photo in the tab.
  let depth = 0;
  const hasFiles = (e) => e.dataTransfer?.types.includes('Files');
  addEventListener('dragenter', (e) => { if (hasFiles(e)) { depth += 1; frame.classList.add('is-over'); } });
  addEventListener('dragleave', (e) => { if (hasFiles(e) && (depth -= 1) <= 0) { depth = 0; frame.classList.remove('is-over'); } });
  addEventListener('dragover', (e) => { if (hasFiles(e)) e.preventDefault(); });
  addEventListener('drop', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0;
    frame.classList.remove('is-over');
    addFiles(e.dataTransfer.files);
  });

  addEventListener('beforeunload', (e) => {
    if (items.some((i) => i.state === 'waiting' || i.state === 'working')) e.preventDefault();
  });
})();
