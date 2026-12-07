import React, { useState, useEffect, useMemo } from 'react';
import Sidebar from './components/Sidebar';
import Navbar from './components/Navbar';
import AssetFleetDashboard from './pages/AssetFleetDashboard';
import RulForecasterSimulator from './pages/RulForecasterSimulator';
import TelemetryAnalytics from './pages/TelemetryAnalytics';
import { fetchAssets, fetchSummary, checkApiHealth, fallbackAssets } from './services/api';

export default function App() {
  const [activeTab, setActiveTab] = useState('fleet');
  const [assets, setAssets] = useState(fallbackAssets);
  const [searchQuery, setSearchQuery] = useState('');
  const [apiOnline, setApiOnline] = useState(false);
  const [summary, setSummary] = useState({
    total_monitored_assets: 5,
    critical_alerts_count: 2,
    warning_degraded_count: 1,
    healthy_nominal_count: 2,
    fleet_average_rul_hours: 816.4
  });
  const [selectedAssetForSim, setSelectedAssetForSim] = useState(fallbackAssets[0]);

  useEffect(() => {
    async function load() {
      const [health, a, s] = await Promise.all([
        checkApiHealth(),
        fetchAssets(),
        fetchSummary()
      ]);
      setApiOnline(Boolean(health?.online));
      if (a && a.length) setAssets(a);
      if (s) setSummary(s);
    }
    load();
  }, []);

  const filteredAssets = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return assets;
    return assets.filter((asset) =>
      [
        asset.asset_id,
        asset.asset_type,
        asset.location,
        asset.maintenance_status,
        asset.anomalous_feature
      ]
        .filter(Boolean)
        .some((val) => String(val).toLowerCase().includes(q))
    );
  }, [assets, searchQuery]);

  const handleSelectAssetForSim = (asset) => {
    setSelectedAssetForSim(asset);
    setActiveTab('forecaster');
  };

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      <Sidebar activeTab={activeTab} setActiveTab={setActiveTab} />

      <div className="flex-1 flex flex-col min-w-0">
        <Navbar
          summary={summary}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          assets={assets}
          apiOnline={apiOnline}
          onSelectAlertAsset={handleSelectAssetForSim}
        />

        <main className="flex-1 p-8 overflow-y-auto">
          <div className="max-w-7xl mx-auto">
            {activeTab === 'fleet' && (
              <AssetFleetDashboard
                assets={filteredAssets}
                searchQuery={searchQuery}
                onResetSearch={() => setSearchQuery('')}
                onSelectAssetForSim={handleSelectAssetForSim}
              />
            )}
            {activeTab === 'forecaster' && (
              <RulForecasterSimulator
                initialAsset={selectedAssetForSim}
              />
            )}
            {activeTab === 'analytics' && (
              <TelemetryAnalytics
                assets={filteredAssets}
                selectedAsset={selectedAssetForSim}
              />
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
