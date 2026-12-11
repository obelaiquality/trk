// 16px inline SVG set, 1.5px stroke, currentColor. No emoji.
const wrap = (body, cls = '') =>
  `<svg class="ico ${cls}" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;

export const ICONS = {
  // status glyphs
  in_progress: wrap('<circle cx="8" cy="8" r="6"/><path d="M8 2a6 6 0 0 1 0 12z" fill="currentColor"/>'),
  blocked: wrap('<circle cx="8" cy="8" r="6"/><path d="M5 8h6"/>'),
  waiting: wrap('<circle cx="8" cy="8" r="6"/><path d="M8 4.8V8l2 1.4"/>'),
  stale: wrap('<circle cx="8" cy="8" r="6" stroke-dasharray="2.2 2.2"/>'),
  parked: wrap('<circle cx="8" cy="8" r="6"/><path d="M6.5 5.8v4.4M9.5 5.8v4.4"/>'),
  done: wrap('<circle cx="8" cy="8" r="6.2" fill="currentColor"/><path d="M5.3 8.2l1.9 1.9 3.5-3.9" stroke="var(--surface)"/>'),
  closed: wrap('<circle cx="8" cy="8" r="6"/><path d="M4.2 11.8l7.6-7.6"/>'),
  // health: shape plus colour
  h_green: wrap('<circle cx="8" cy="8" r="3.6" fill="currentColor" stroke="none"/>', 'h'),
  h_amber: wrap('<rect x="4.4" y="4.4" width="7.2" height="7.2" rx="1.8" transform="rotate(45 8 8)" fill="currentColor" stroke="none"/>', 'h'),
  h_red: wrap('<path d="M8 3.2l5 8.6H3z" fill="currentColor" stroke-width="1" stroke-linejoin="round"/>', 'h'),
  // priority bars
  p1: wrap('<path d="M3.5 12V9M8 12V6M12.5 12V3" stroke-width="2"/>', 'p'),
  p2: wrap('<path d="M3.5 12V9M8 12V6" stroke-width="2"/><path d="M12.5 12V3" stroke-width="2" opacity="0.25"/>', 'p'),
  p3: wrap('<path d="M3.5 12V9" stroke-width="2"/><path d="M8 12V6M12.5 12V3" stroke-width="2" opacity="0.25"/>', 'p'),
  // navigation and UI
  inbox: wrap('<path d="M2.5 9.5l1.6-5.3h7.8l1.6 5.3v3.3h-11z"/><path d="M2.5 9.5h3.2l.8 1.6h3l.8-1.6h3.2"/>'),
  calendar: wrap('<rect x="2.5" y="3.5" width="11" height="10" rx="1.5"/><path d="M2.5 6.5h11M5.5 2v3M10.5 2v3"/>'),
  hourglass: wrap('<path d="M4.5 2.5h7M4.5 13.5h7M5 2.5c0 3 3 3.5 3 5.5s-3 2.5-3 5.5M11 2.5c0 3-3 3.5-3 5.5s3 2.5 3 5.5"/>'),
  mail: wrap('<rect x="2" y="3.5" width="12" height="9" rx="1.5"/><path d="M2.5 5l5.5 4 5.5-4"/>'),
  send: wrap('<path d="M13.5 2.5l-11 4.6 4.2 1.7 1.7 4.2z"/><path d="M6.7 8.8l3.3-3.3"/>'),
  all: wrap('<path d="M3 4.5h10M3 8h10M3 11.5h10"/>'),
  folder: wrap('<path d="M2 4.5a1 1 0 0 1 1-1h3l1.5 1.7H13a1 1 0 0 1 1 1V12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z"/>'),
  shield: wrap('<path d="M8 2l5 1.8v4c0 2.8-2.1 4.7-5 6-2.9-1.3-5-3.2-5-6v-4z"/>'),
  scale: wrap('<path d="M8 2.5v11M4 13.5h8M3 5.5h10"/><path d="M3 5.5l-1.5 4a2 2 0 0 0 3 0zM13 5.5l-1.5 4a2 2 0 0 0 3 0z"/>'),
  unclear: wrap('<circle cx="8" cy="8" r="6"/><path d="M6.2 6.4a1.9 1.9 0 1 1 2.8 1.7c-.6.3-1 .7-1 1.4M8 11.4v.1"/>'),
  alert: wrap('<path d="M8 2.5l6 10.5H2z"/><path d="M8 6.8v3M8 11.6v.1"/>'),
  log: wrap('<path d="M3 3.5h10M3 6.5h10M3 9.5h6M3 12.5h8"/>'),
  coin: wrap('<circle cx="8" cy="8" r="5.8"/><path d="M8 4.8v6.4M6.2 6.6c0-.8.8-1.3 1.8-1.3s1.8.5 1.8 1.2c0 1.8-3.6.9-3.6 2.7 0 .7.8 1.2 1.8 1.2s1.8-.5 1.8-1.3"/>'),
  search: wrap('<circle cx="7" cy="7" r="4.2"/><path d="M10.3 10.3L13.5 13.5"/>'),
  close: wrap('<path d="M4 4l8 8M12 4l-8 8"/>'),
  copy: wrap('<rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/><path d="M10.5 5.5v-1a1.5 1.5 0 0 0-1.5-1.5H4.5A1.5 1.5 0 0 0 3 4.5V9a1.5 1.5 0 0 0 1.5 1.5h1"/>'),
  chev: wrap('<path d="M6 4l4 4-4 4"/>'),
  chevd: wrap('<path d="M4 6l4 4 4-4"/>'),
  plus: wrap('<path d="M8 3v10M3 8h10"/>'),
  check: wrap('<path d="M3.5 8.5l3 3 6-6.5"/>'),
  sidebar: wrap('<rect x="2" y="3" width="12" height="10" rx="1.5"/><path d="M6 3v10"/>'),
  sun: wrap('<circle cx="8" cy="8" r="2.8"/><path d="M8 2v1.5M8 12.5V14M2 8h1.5M12.5 8H14M3.8 3.8l1 1M11.2 11.2l1 1M12.2 3.8l-1 1M4.8 11.2l-1 1"/>'),
  moon: wrap('<path d="M13 9.5A5.5 5.5 0 0 1 6.5 3a5.5 5.5 0 1 0 6.5 6.5z"/>'),
  filter: wrap('<path d="M2.5 4h11M4.5 8h7M6.5 12h3"/>'),
  cmd: wrap('<path d="M6 6V4.5A1.5 1.5 0 1 0 4.5 6H6zm0 0h4m-4 0v4m4-4V4.5A1.5 1.5 0 1 1 11.5 6H10zm0 0v4m0 0H6m4 0v1.5a1.5 1.5 0 1 0 1.5-1.5H10zm-4 0v1.5A1.5 1.5 0 1 1 4.5 10H6z"/>'),
  snooze: wrap('<circle cx="8" cy="8.5" r="5"/><path d="M8 6v2.7l1.6 1M3 3l2 1.5M13 3l-2 1.5"/>'),
  user: wrap('<circle cx="8" cy="5.5" r="2.5"/><path d="M3 13.5c.6-2.4 2.5-3.5 5-3.5s4.4 1.1 5 3.5"/>'),
  edit: wrap('<path d="M3 13l.6-2.8L10.8 3a1.4 1.4 0 0 1 2 2l-7.2 7.2z"/>'),
  more: wrap('<circle cx="3.5" cy="8" r="0.8" fill="currentColor"/><circle cx="8" cy="8" r="0.8" fill="currentColor"/><circle cx="12.5" cy="8" r="0.8" fill="currentColor"/>'),
  expand: wrap('<path d="M9 3h4v4M7 13H3V9M13 3L9 7M3 13l4-4"/>'),
  autopilot: wrap('<path d="M2 8.5h3l1.8-4.5 2.6 8 1.8-3.5H14"/>'),
  undo: wrap('<path d="M5.5 3.5L3 6l2.5 2.5"/><path d="M3 6h5.5a3.5 3.5 0 0 1 0 7H6"/>'),
};

// Category marks: abstract geometric shapes, no pictograms. Drawn on the same 16px grid and 1.5px stroke as the set above.
export const CATEGORY_MARKS = ['circle', 'triangle', 'square', 'diamond', 'hexagon', 'plus_circle', 'pentagon', 'cross', 'star', 'octagon', 'chevron', 'grid4',
  'bars', 'dots2', 'dots3', 'concentric', 'lines', 'split', 'dotted', 'rsquare', 'ring', 'quarter', 'half', 'circle_fill'];
const MARK_LABEL = { circle: 'Circle', circle_fill: 'Solid circle', square: 'Square', rsquare: 'Rounded square', triangle: 'Triangle', diamond: 'Diamond', hexagon: 'Hexagon', pentagon: 'Pentagon', octagon: 'Octagon', ring: 'Ring', half: 'Half circle', quarter: 'Quarter circle', dots2: 'Two dots', dots3: 'Three dots', grid4: 'Four dots', bars: 'Bars', cross: 'Cross', plus_circle: 'Plus in a circle', chevron: 'Chevron', lines: 'Stacked lines', concentric: 'Concentric circles', split: 'Split square', dotted: 'Dotted circle', star: 'Star outline' };
export const markLabel = (id) => MARK_LABEL[id] || id;
const MARKS = {
  circle: '<circle cx="8" cy="8" r="5.5"/>',
  circle_fill: '<circle cx="8" cy="8" r="5.5" fill="currentColor"/>',
  square: '<rect x="2.75" y="2.75" width="10.5" height="10.5"/>',
  rsquare: '<rect x="2.75" y="2.75" width="10.5" height="10.5" rx="3"/>',
  triangle: '<path d="M8 2.8L14 13H2z"/>',
  diamond: '<path d="M8 2L14 8L8 14L2 8z"/>',
  hexagon: '<path d="M8 2l5.2 3v6L8 14l-5.2-3V5z"/>',
  pentagon: '<path d="M8 2l5.8 4.2-2.2 6.8H4.4L2.2 6.2z"/>',
  octagon: '<path d="M5.4 2h5.2L14 5.4v5.2L10.6 14H5.4L2 10.6V5.4z"/>',
  ring: '<circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2" fill="currentColor"/>',
  half: '<circle cx="8" cy="8" r="5.5"/><path d="M8 2.5a5.5 5.5 0 0 1 0 11z" fill="currentColor"/>',
  quarter: '<circle cx="8" cy="8" r="5.5"/><path d="M8 8V2.5A5.5 5.5 0 0 1 13.5 8z" fill="currentColor"/>',
  dots2: '<circle cx="5" cy="8" r="2" fill="currentColor"/><circle cx="11" cy="8" r="2" fill="currentColor"/>',
  dots3: '<circle cx="3.5" cy="8" r="1.4" fill="currentColor"/><circle cx="8" cy="8" r="1.4" fill="currentColor"/><circle cx="12.5" cy="8" r="1.4" fill="currentColor"/>',
  grid4: '<circle cx="5" cy="5" r="1.6" fill="currentColor"/><circle cx="11" cy="5" r="1.6" fill="currentColor"/><circle cx="5" cy="11" r="1.6" fill="currentColor"/><circle cx="11" cy="11" r="1.6" fill="currentColor"/>',
  bars: '<path d="M4 13V8M8 13V3M12 13V6"/>',
  cross: '<path d="M4 4l8 8M12 4l-8 8"/>',
  plus_circle: '<circle cx="8" cy="8" r="5.5"/><path d="M8 5.5v5M5.5 8h5"/>',
  chevron: '<path d="M5 3l5 5-5 5"/>',
  lines: '<path d="M3 4h10M3 8h10M3 12h10"/>',
  concentric: '<circle cx="8" cy="8" r="5.8"/><circle cx="8" cy="8" r="3"/>',
  split: '<rect x="2.75" y="2.75" width="10.5" height="10.5"/><path d="M8 2.75v10.5" /><path d="M2.75 2.75h5.25v10.5H2.75z" fill="currentColor"/>',
  dotted: '<circle cx="8" cy="8" r="5.5" stroke-dasharray="1.2 2.6"/>',
  star: '<path d="M8 2l1.7 4.2L14 6.6l-3.3 2.9 1 4.5L8 11.2 4.3 14l1-4.5L2 6.6l4.3-.4z"/>',
};
for (const k of CATEGORY_MARKS) ICONS['cat_' + k] = wrap(MARKS[k]);

export const icon = (name) => ICONS[name] || '';
