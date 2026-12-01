import { useEffect, useId, useRef, useState } from 'react';
import { ArrowDown, ArrowUp, CornerDownLeft, Search } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export interface Command {
  id: string;
  label: string;
  detail?: string;
  group: string;
  icon: LucideIcon;
  disabled?: boolean;
  run: () => void;
}

export default function CommandPalette({ commands, onClose }: { commands: Command[]; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const listID = useId();
  const filtered = commands.filter(command => !command.disabled && (command.label + ' ' + (command.detail || '') + ' ' + command.group).toLowerCase().includes(query.toLowerCase().trim())).slice(0, 50);
  const selected = Math.min(active, Math.max(filtered.length - 1, 0));
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    return () => { if (element?.open) element.close(); if (previous?.isConnected) previous.focus(); };
  }, []);
  useEffect(() => { list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }); }, [selected]);
  const choose = (command: Command) => { onClose(); requestAnimationFrame(() => command.run()); };
  return <dialog ref={dialog} className="command-dialog" aria-label="工作台指令栏" onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === dialog.current) onClose(); }}><div className="command-search"><Search size={19} /><input autoFocus role="combobox" aria-label="搜索指令、项目与实验" aria-autocomplete="list" aria-expanded="true" aria-controls={listID} aria-activedescendant={filtered.length ? listID + '-' + selected : undefined} value={query} placeholder="搜索指令、项目或实验…" onChange={event => { setQuery(event.target.value); setActive(0); }} onKeyDown={event => {
    if (event.key === 'ArrowDown') { event.preventDefault(); setActive(value => filtered.length ? (value + 1) % filtered.length : 0); }
    if (event.key === 'ArrowUp') { event.preventDefault(); setActive(value => filtered.length ? (value - 1 + filtered.length) % filtered.length : 0); }
    if (event.key === 'Enter' && filtered[selected]) { event.preventDefault(); choose(filtered[selected]); }
  }} /><button onClick={onClose} aria-label="关闭指令栏"><kbd>Esc</kbd></button></div><div className="command-results" id={listID} ref={list} role="listbox" aria-label="可用指令">{filtered.length ? filtered.map((command, index) => <div key={command.id}>{(index === 0 || filtered[index - 1].group !== command.group) && <div className="command-group" role="presentation">{command.group}</div>}<button id={listID + '-' + index} role="option" aria-selected={selected === index} tabIndex={-1} className="command-option" onMouseMove={() => setActive(index)} onClick={() => choose(command)}><command.icon size={17} /><span><strong>{command.label}</strong>{command.detail && <small>{command.detail}</small>}</span>{selected === index && <CornerDownLeft size={15} />}</button></div>) : <div className="command-empty">没有匹配的指令或实验。</div>}</div><footer className="command-footer"><span><ArrowUp size={11} /><ArrowDown size={11} />选择</span><span><CornerDownLeft size={12} />执行</span><span><kbd>Esc</kbd>关闭</span></footer></dialog>;
}
