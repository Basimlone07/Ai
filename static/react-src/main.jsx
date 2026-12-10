import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import PromptBar from './PromptBar.jsx';
import ThoughtLine from './ThoughtLine.jsx';
import LineSidebar from './LineSidebar.jsx';

const send = (name, detail = {}) => window.dispatchEvent(new CustomEvent(name, { detail }));

function ComposerIsland() {
  const [busy, setBusy] = useState(false);
  const [configuredModel, setConfiguredModel] = useState('');
  useEffect(() => {
    const onBusy = event => setBusy(Boolean(event.detail?.busy));
    const onFocus = () => document.querySelector('#prompt-bar-island textarea')?.focus();
    const onModelConfig = event => setConfiguredModel(String(event.detail?.model || '').trim());
    window.addEventListener('basim:generation-state', onBusy);
    window.addEventListener('basim:focus-composer', onFocus);
    window.addEventListener('basim:model-config', onModelConfig);
    const configuredLabel = document.getElementById('configuredModelLabel')?.textContent?.trim();
    if (configuredLabel && configuredLabel !== 'Loading model…') setConfiguredModel(configuredLabel);
    return () => {
      window.removeEventListener('basim:generation-state', onBusy);
      window.removeEventListener('basim:focus-composer', onFocus);
      window.removeEventListener('basim:model-config', onModelConfig);
    };
  }, []);
  return (
    <PromptBar
      placeholder="Message BASIM'S AI..."
      sources={[]}
      commands={[]}
      models={configuredModel ? [{ key: configuredModel, name: 'NVIDIA Nemotron 3.5 Lightning' }] : []}
      defaultModel={configuredModel}
      efforts={[]}
      busy={busy}
      background="#1D1F22"
      color="#F1F1EF"
      menuBackground="#25282C"
      sparkColor="#A7A9AC"
      sparkBoost={0.55}
      width={860}
      radius={14}
      onSend={text => send('basim:chat-submit', { text })}
      onStop={() => send('basim:chat-stop')}
    />
  );
}

function ThoughtStatusIsland() {
  const [status, setStatus] = useState(null);
  useEffect(() => {
    let hideTimer;
    const onStatus = event => {
      clearTimeout(hideTimer);
      const { busy, label } = event.detail || {};
      if (busy) setStatus({ busy: true, label: label || 'Preparing response' });
      else {
        setStatus({ busy: false, label: label || 'Response complete' });
        hideTimer = setTimeout(() => setStatus(null), 1200);
      }
    };
    window.addEventListener('basim:generation-status', onStatus);
    return () => {
      clearTimeout(hideTimer);
      window.removeEventListener('basim:generation-status', onStatus);
    };
  }, []);
  if (!status) return null;
  return (
    <ThoughtLine
      label={status.label}
      doneLabel={status.label}
      working={status.busy}
      showTimer={false}
      steps={[]}
      collapsible={false}
      collapseOnSettle={false}
      color="#A7A9AC"
      glyphColor="#A7A9AC"
      fontSize={12}
      shimmer={status.busy}
    />
  );
}

function SidebarIsland() {
  const items = ['New chat', 'Chat history', 'Settings', 'About'];
  const navigate = (index) => {
    if (index === 0) document.getElementById('newChatBtn')?.click();
    if (index === 1) {
      document.getElementById('conversationSearchInput')?.focus();
      document.querySelector('.sidebar-history-container')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
    if (index === 2) document.getElementById('settingsBtn')?.click();
    if (index === 3) document.getElementById('aboutBtn')?.click();
  };
  return (
    <LineSidebar
      items={items}
      accentColor="#F1F1EF"
      textColor="#A7A9AC"
      markerColor="#34373B"
      showIndex={false}
      showMarker={false}
      maxShift={7}
      itemGap={4}
      fontSize={0.86}
      proximityRadius={100}
      defaultActive={null}
      className="basim-line-sidebar"
      onItemClick={navigate}
    />
  );
}

const mounts = [
  ['prompt-bar-island', ComposerIsland],
  ['thought-line-island', ThoughtStatusIsland],
  ['line-sidebar-island', SidebarIsland]
];
mounts.forEach(([id, Component]) => {
  const node = document.getElementById(id);
  if (node) createRoot(node).render(<Component />);
});
