// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
(function () {
  try {
    var saved = window.localStorage.getItem('dxos.theme');
    var mode = saved === 'light' || saved === 'dark' || saved === 'system' ? saved : 'system';
    document.documentElement.dataset.theme = mode;
  } catch (e) {
    document.documentElement.dataset.theme = 'system';
  }
})();
