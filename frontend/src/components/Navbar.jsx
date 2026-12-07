import React, { useState } from 'react';
import { Bell, Search, Radio, X, AlertTriangle, Clock, Shield } from 'lucide-react';

export default function Navbar({
  summary,
  searchQuery = '',
  onSearchChange,
  assets = [],
  apiOnline = false,
  actorRole = 'reliability_engineer',
  onRoleChange,
  onSelectAlertAsset
}) {
  const [alertsOpen, setAlertsOpen] = useState(false);
  const alertAssets = assets.filter(
    (a) =>
      a.maintenance_status === 'CRITICAL_ALERT' ||
      a.maintenance_status === 'DEGRADED_WARNING' ||
      a.maintenance_status === 'SENSOR_FAULT_SUSPECTED'
  );

  return (
    <header className="h-16 bg-slate-900/80 backdrop-blur border-b border-slate-800 px-6 flex items-center justify-between sticky top-0 z-20">
      <div className="flex items-center space-x-3">
        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            aria-label="Search assets"
            value={searchQuery}
            onChange={(e) => onSearchChange?.(e.target.value)}
            placeholder="Search Machinery, Telemetry Sensors, CNCs..."
            className="w-72 bg-slate-800/80 border border-slate-700/60 rounded-lg pl-9 pr-8 py-1.5 text-xs text-slate-200 placeholder-slate-400 focus:outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500 transition-all"
          />
          {searchQuery && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => onSearchChange?.('')}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
        <div className="flex items-center space-x-2 text-xs font-mono text-slate-400 bg-slate-800/50 px-3 py-1.5 rounded border border-slate-700/40">
          <Radio className={`w-3.5 h-3.5 ${apiOnline ? 'text-emerald-400 animate-pulse' : 'text-amber-400'}`} />
          <span>{apiOnline ? 'FastAPI Connected' : 'Local Fallback Active'}</span>
        </div>
      </div>

      <div className="flex items-center space-x-3">
        <div className="flex items-center space-x-2 text-xs font-mono">
          <div className="px-2.5 py-1 rounded bg-rose-500/10 text-rose-400 border border-rose-500/20 font-bold flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-rose-500 animate-ping"></span>
            {summary.critical_alerts_count} Critical
          </div>
          <div className="px-2.5 py-1 rounded bg-amber-500/10 text-amber-400 border border-amber-500/20 font-bold">
            {summary.warning_degraded_count} Warning
          </div>
          <div className="px-2.5 py-1 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-bold">
            {summary.healthy_nominal_count} Nominal
          </div>
        </div>

        <div className="h-7 w-[1px] bg-slate-800"></div>

        <div className="relative">
          <button
            type="button"
            aria-label="Toggle maintenance alerts"
            onClick={() => setAlertsOpen((open) => !open)}
            className="relative p-2 text-slate-300 hover:text-white hover:bg-slate-800 rounded-lg transition-colors"
          >
            <Bell className="w-4 h-4" />
            {alertAssets.length > 0 && (
              <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-rose-500"></span>
            )}
          </button>

          {alertsOpen && (
            <div className="absolute right-0 mt-2 w-80 bg-slate-900 border border-slate-700 rounded-xl shadow-2xl p-3 z-30 space-y-2">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                <span className="text-xs font-bold text-white">Active Asset Alerts ({alertAssets.length})</span>
                <button
                  type="button"
                  onClick={() => setAlertsOpen(false)}
                  className="text-slate-400 hover:text-white"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              {alertAssets.length === 0 ? (
                <div className="text-xs text-slate-400 py-2">All monitored assets nominal.</div>
              ) : (
                alertAssets.map((asset) => {
                  const isCrit = asset.maintenance_status === 'CRITICAL_ALERT';
                  return (
                    <button
                      type="button"
                      key={asset.asset_id}
                      onClick={() => {
                        setAlertsOpen(false);
                        onSelectAlertAsset?.(asset);
                      }}
                      className="w-full text-left p-2.5 rounded-lg bg-slate-950/70 hover:bg-slate-800 border border-slate-800 transition-colors"
                    >
                      <div className="flex items-center justify-between text-xs font-mono">
                        <span className="font-bold text-white flex items-center gap-1.5">
                          {isCrit ? (
                            <AlertTriangle className="w-3.5 h-3.5 text-rose-400" />
                          ) : (
                            <Clock className="w-3.5 h-3.5 text-amber-400" />
                          )}
                          {asset.asset_id}
                        </span>
                        <span className={isCrit ? 'text-rose-400 font-bold' : 'text-amber-400 font-bold'}>
                          {asset.estimated_rul_hours}h RUL
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                        {asset.recommended_action}
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          )}
        </div>

        <div className="flex items-center space-x-2 pl-1">
          <Shield className="w-3.5 h-3.5 text-cyan-400" />
          <select
            aria-label="Active RBAC Role"
            value={actorRole}
            onChange={(e) => onRoleChange?.(e.target.value)}
            className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-[11px] font-mono text-cyan-300 focus:outline-none focus:border-cyan-500"
          >
            <option value="reliability_engineer">Role: Reliability Eng</option>
            <option value="operator">Role: Operator</option>
            <option value="agent">Role: AI Agent (Gated)</option>
            <option value="admin">Role: Admin</option>
          </select>
        </div>
      </div>
    </header>
  );
}
