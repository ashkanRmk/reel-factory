// hero timeline, karaoke caption, copy buttons, star count
(function () {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // a 58:40 talk as 150 waveform bars; each reel uses a few non-adjacent moments
  const tl = document.getElementById("timeline");
  if (tl) {
    const N = 150, marks = { a: [[10, 14], [80, 85], [30, 33]], b: [[52, 58], [118, 121]], c: [[96, 100], [20, 23], [135, 139], [64, 67]] };
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < N; i++) {
      const s = document.createElement("span");
      const h = 18 + 70 * Math.abs(Math.sin(i * 0.37) * 0.5 + rnd() * 0.6);
      s.style.height = Math.min(100, h) + "%";
      for (const k in marks) if (marks[k].some(([a, b]) => i >= a && i <= b)) s.className = k;
      tl.appendChild(s);
    }
  }

  // karaoke: words light up one by one, right to left as written
  const k = document.getElementById("karaoke");
  if (k) {
    const words = k.textContent.trim().split(/\s+/);
    k.innerHTML = words.map((w) => `<span class="w">${w}</span>`).join(" ");
    const ws = [...k.querySelectorAll(".w")];
    if (reduce) ws.forEach((w) => w.classList.add("on"));
    else {
      let i = 0;
      setInterval(() => {
        ws.forEach((w, j) => { w.classList.toggle("on", j < i); w.classList.toggle("now", j === i); });
        i = (i + 1) % (ws.length + 3);
      }, 420);
    }
  }

  // copy buttons
  document.querySelectorAll(".copy").forEach((b) => b.addEventListener("click", async () => {
    const text = b.parentElement.querySelector("code").textContent;
    try {
      await navigator.clipboard.writeText(text);
      b.textContent = "Copied"; b.classList.add("done");
    } catch { b.textContent = "Select and copy"; }
    setTimeout(() => { b.textContent = "Copy"; b.classList.remove("done"); }, 1800);
  }));

  // live star count (shown only when there is one)
  fetch("https://api.github.com/repos/ashkanRmk/reel-factory").then((r) => (r.ok ? r.json() : null)).then((d) => {
    const n = d && d.stargazers_count;
    if (n > 0) { const el = document.getElementById("stars"); el.textContent = n.toLocaleString("en"); el.hidden = false; }
  }).catch(() => {});
})();
