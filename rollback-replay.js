{
  const get = id => document.getElementById(`replay-${id}`);
  const start = get('start');
  const toggle = get('toggle');
  const position = get('position');
  const status = get('state');
  const trace = get('trace');
  const speed = get('speed');

  function element(tag, value) {
    const node = document.createElement(tag);
    if (value !== undefined) node.textContent = value;
    return node;
  }

  const seconds = ms => `${(ms / 1000).toFixed(2)} s`;

  function installReplay(recording) {
    const {events, requests, source, startedAt, targetIntervalMs} = recording;
    const outcomes = requests.map(request => ({
      ...request,
      completedAt: request.atMs + request.durationMs,
    })).sort((a, b) => a.completedAt - b.completedAt);
    const duration = Math.ceil(Math.max(outcomes.at(-1).completedAt, events.at(-1).atMs));
    const link = get('source');
    link.href = `https://github.com/Jocozo/kube-delivery-demo/actions/runs/${source.runId}/attempts/${source.attempt}`;
    link.textContent = `Actions run ${source.runId} · attempt ${source.attempt}`;
    get('date').textContent = new Date(startedAt).toISOString().replace('T', ' ').replace('Z', ' UTC');
    get('total').textContent = requests.length;
    const maxGap = requests.slice(1).reduce((max, request, index) =>
      Math.max(max, request.atMs - requests[index].atMs), 0);
    get('scope').textContent = `One in-cluster probe sampled the Service at a ${targetIntervalMs} ms target interval. `
      + `The largest gap between request starts was ${Math.round(maxGap)} ms. Replica names use aliases from this run.`;

    const eventRows = events.map(event => {
      const row = element('li');
      row.dataset.kind = event.kind;
      const time = element('time', `+${seconds(event.atMs)}`);
      time.dateTime = new Date(Date.parse(startedAt) + event.atMs).toISOString();
      const detail = element('p', event.detail);
      row.append(time, element('strong', event.title), detail);
      get('events').append(row);
      return {row, detail};
    });

    const ticks = outcomes.map(request => {
      const tick = element('span');
      tick.className = 'replay-tick';
      tick.style.left = `${request.atMs / duration * 100}%`;
      get(request.ok ? 'chart-ok' : 'chart-failed').append(tick);
      return tick;
    });

    let elapsed = 0;
    let shownRequests = -1;
    let visibleEvent = -2;
    let playing = false;
    let frame;
    let previousFrame;

    function render() {
      position.value = Math.round(elapsed);
      position.setAttribute('aria-valuetext', `${seconds(elapsed)} of ${seconds(duration)}`);
      get('clock').textContent = `${seconds(elapsed)} / ${seconds(duration)}`;
      const eventIndex = events.findLastIndex(event => event.atMs <= elapsed);
      if (eventIndex !== visibleEvent) {
        visibleEvent = eventIndex;
        eventRows.forEach(({row, detail}, index) => {
          row.dataset.seen = String(index <= visibleEvent);
          detail.hidden = index > visibleEvent;
          if (index === visibleEvent) row.setAttribute('aria-current', 'step');
          else row.removeAttribute('aria-current');
        });
      }

      const count = outcomes.findLastIndex(request => request.completedAt <= elapsed) + 1;
      if (count === shownRequests) return;
      shownRequests = count;
      const completed = outcomes.slice(0, count);
      const succeeded = completed.filter(request => request.ok).length;
      get('ok').textContent = succeeded;
      get('failed').textContent = count - succeeded;
      ticks.forEach((tick, index) => { tick.hidden = index >= count; });

      const rows = completed.slice(-8).reverse().map(request => {
        const row = element('tr');
        const outcome = request.ok ? `HTTP ${request.httpStatus}`
          : request.httpStatus ? `Failed · HTTP ${request.httpStatus}` : 'No HTTP response';
        const outcomeCell = element('td', outcome);
        outcomeCell.className = request.ok ? 'ok' : 'bad';
        row.append(element('td', `+${seconds(request.atMs)}`), outcomeCell,
          element('td', `${request.durationMs.toFixed(1)} ms`), element('td', request.replica ?? '—'));
        return row;
      });
      if (!rows.length) {
        const empty = element('td', 'Responses appear as the recording plays.');
        empty.colSpan = 4;
        const row = element('tr');
        row.append(empty);
        rows.push(row);
      }
      trace.replaceChildren(...rows);
    }

    function pause(message) {
      playing = false;
      cancelAnimationFrame(frame);
      toggle.textContent = 'Play';
      status.textContent = message;
    }

    function advance(now) {
      elapsed = Math.min(duration, elapsed + (now - previousFrame) * Number(speed.value));
      previousFrame = now;
      render();
      if (elapsed === duration) pause('Replay complete.');
      else frame = requestAnimationFrame(advance);
    }

    function play() {
      if (elapsed >= duration) elapsed = 0;
      playing = true;
      previousFrame = performance.now();
      toggle.textContent = 'Pause';
      status.textContent = 'Playing recorded evidence.';
      render();
      frame = requestAnimationFrame(advance);
    }

    start.addEventListener('click', () => {
      cancelAnimationFrame(frame);
      elapsed = 0;
      play();
    });
    toggle.addEventListener('click', () => playing ? pause('Replay paused.') : play());
    position.addEventListener('input', () => {
      elapsed = Number(position.value);
      pause(elapsed === duration ? 'End of recording.' : 'Replay paused.');
      render();
    });
    position.max = duration;
    get('content').hidden = false;
    start.disabled = false;
    toggle.disabled = false;
    status.textContent = 'Ready to replay.';
    render();
  }

  fetch('/api/rollback-replay')
    .then(response => {
      if (!response.ok) throw new Error('Recording unavailable');
      return response.json();
    })
    .then(recording => {
      if (recording.schemaVersion !== 1 || !/^\d+$/.test(recording.source?.runId)
          || !Number.isInteger(recording.source.attempt) || recording.source.attempt < 1
          || !recording.events?.length || !recording.requests?.length) {
        throw new Error('Unsupported recording');
      }
      installReplay(recording);
    })
    .catch(() => { status.textContent = 'Recorded evidence is unavailable.'; });
}
