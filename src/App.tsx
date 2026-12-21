/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { useMemo, useState } from 'react';
import { Check, Copy, Download, ExternalLink, Plus, RotateCcw, Trash2 } from 'lucide-react';
import defaultConfigJson from '../config.json';
import generateIcsSource from '../generate_ics.py?raw';
import workflowSource from '../.github/workflows/update-calendar.yml?raw';
import readmeSource from '../README.md?raw';

type LeagueKey = 'nfl' | 'nba' | 'mlb' | 'nhl' | 'mls' | 'ncaaf' | 'ncaab' | 'ncaaw';
type FileKey = 'config.json' | 'generate_ics.py' | '.github/workflows/update-calendar.yml' | 'README.md';

interface SportsConfig {
  calendar_name: string;
  teams: Record<LeagueKey, string[]>;
  series: {
    f1: boolean;
  };
}

interface LeagueMeta {
  key: LeagueKey;
  label: string;
  name: string;
  duration: string;
  directoryUrl: string;
  note: string;
}

const LEAGUES: LeagueMeta[] = [
  {
    key: 'nfl',
    label: 'NFL',
    name: 'National Football League',
    duration: '3.5 hr',
    directoryUrl: 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams',
    note: 'Standard abbreviations (e.g., CIN, CLE)',
  },
  {
    key: 'nba',
    label: 'NBA',
    name: 'National Basketball Association',
    duration: '2.5 hr',
    directoryUrl: 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams',
    note: 'Standard abbreviations (e.g., CLE)',
  },
  {
    key: 'mlb',
    label: 'MLB',
    name: 'Major League Baseball',
    duration: '3.0 hr',
    directoryUrl: 'https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/teams',
    note: 'Standard abbreviations (e.g., CIN, CLE)',
  },
  {
    key: 'nhl',
    label: 'NHL',
    name: 'National Hockey League',
    duration: '2.5 hr',
    directoryUrl: 'https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/teams',
    note: 'Standard abbreviations (e.g., CBJ)',
  },
  {
    key: 'mls',
    label: 'MLS',
    name: 'Major League Soccer',
    duration: '2.0 hr',
    directoryUrl: 'https://site.api.espn.com/apis/site/v2/sports/soccer/usa.1/teams',
    note: 'Club abbreviations (e.g., CLB)',
  },
  {
    key: 'ncaaf',
    label: 'NCAAF',
    name: 'College Football',
    duration: '3.5 hr',
    directoryUrl:
      'https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams?limit=1000',
    note: 'Numeric ID 194 avoids OSU collision',
  },
  {
    key: 'ncaab',
    label: 'NCAAB',
    name: "Men's College Basketball",
    duration: '2.0 hr',
    directoryUrl:
      'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams?limit=1000',
    note: 'Abbreviation or numeric ID (OSU = 194)',
  },
  {
    key: 'ncaaw',
    label: 'NCAAW',
    name: "Women's College Basketball",
    duration: '2.0 hr',
    directoryUrl:
      'https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/teams?limit=1000',
    note: 'Abbreviation or numeric ID (OSU = 194)',
  },
];

function cloneDefaultConfig(): SportsConfig {
  return {
    calendar_name: defaultConfigJson.calendar_name,
    teams: Object.fromEntries(
      LEAGUES.map(({ key }) => [key, [...(defaultConfigJson.teams[key] ?? [])]]),
    ) as Record<LeagueKey, string[]>,
    series: {
      f1: Boolean(defaultConfigJson.series.f1),
    },
  };
}

function emptyDraftTeams(): Record<LeagueKey, string> {
  return Object.fromEntries(LEAGUES.map(({ key }) => [key, ''])) as Record<LeagueKey, string>;
}

const INITIAL_CONFIG: SportsConfig = cloneDefaultConfig();

function downloadTextFile(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename.split('/').pop() ?? filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export default function App() {
  const [config, setConfig] = useState<SportsConfig>(INITIAL_CONFIG);
  const [activeFile, setActiveFile] = useState<FileKey>('generate_ics.py');
  const [draftTeams, setDraftTeams] = useState<Record<LeagueKey, string>>(emptyDraftTeams);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const formattedConfig = useMemo(() => `${JSON.stringify(config, null, 2)}\n`, [config]);

  const files: { key: FileKey; label: string; subtitle: string; content: string }[] = useMemo(
    () => [
      {
        key: 'config.json',
        label: 'config.json',
        subtitle: 'Teams & series configuration',
        content: formattedConfig,
      },
      {
        key: 'generate_ics.py',
        label: 'generate_ics.py',
        subtitle: 'Python 3.12 stdlib generator',
        content: generateIcsSource,
      },
      {
        key: '.github/workflows/update-calendar.yml',
        label: 'update-calendar.yml',
        subtitle: 'Daily GitHub Actions workflow',
        content: workflowSource,
      },
      {
        key: 'README.md',
        label: 'README.md',
        subtitle: 'Setup & Fastmail guide',
        content: readmeSource,
      },
    ],
    [formattedConfig],
  );

  const selectedFile = files.find((f) => f.key === activeFile) ?? files[0];

  const totalTeams = useMemo(
    () => Object.values(config.teams).reduce((sum, list) => sum + list.length, 0),
    [config.teams],
  );

  async function handleCopy(key: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((current) => (current === key ? null : current));
      }, 1800);
    } catch {
      setCopiedKey(null);
    }
  }

  function handleAddTeam(league: LeagueKey) {
    const raw = draftTeams[league].trim();
    if (!raw) return;
    const normalized = /^\d+$/.test(raw) ? raw : raw.toUpperCase();
    setConfig((prev) => {
      if (prev.teams[league].some((item) => item.toUpperCase() === normalized.toUpperCase())) {
        return prev;
      }
      return {
        ...prev,
        teams: {
          ...prev.teams,
          [league]: [...prev.teams[league], normalized],
        },
      };
    });
    setDraftTeams((prev) => ({ ...prev, [league]: '' }));
  }

  function handleRemoveTeam(league: LeagueKey, team: string) {
    setConfig((prev) => ({
      ...prev,
      teams: {
        ...prev.teams,
        [league]: prev.teams[league].filter((item) => item !== team),
      },
    }));
  }

  function handleResetConfig() {
    setConfig(cloneDefaultConfig());
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-8 px-6">
          <a
            href="#files"
            className="text-base font-semibold tracking-tight text-slate-900 whitespace-nowrap shrink-0"
          >
            My Sports Calendar
          </a>

          <nav className="hidden md:flex items-center gap-6 text-sm font-medium text-slate-600">
            <a href="#files" className="hover:text-slate-900 transition-colors whitespace-nowrap shrink-0">
              Files
            </a>
            <a href="#config" className="hover:text-slate-900 transition-colors whitespace-nowrap shrink-0">
              Config
            </a>
            <a href="#setup" className="hover:text-slate-900 transition-colors whitespace-nowrap shrink-0">
              Setup
            </a>
            <a href="#lookup" className="hover:text-slate-900 transition-colors whitespace-nowrap shrink-0">
              Lookup
            </a>
          </nav>

          <button
            type="button"
            onClick={() => downloadTextFile('config.json', formattedConfig)}
            className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 whitespace-nowrap shrink-0 cursor-pointer"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            Download config.json
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-10 space-y-14">
        {/* Intro */}
        <section className="max-w-3xl space-y-4">
          <h1
            className="text-3xl sm:text-4xl font-semibold tracking-tight text-slate-900"
            style={{ textWrap: 'balance' }}
          >
            Zero-dependency sports calendar feed for Fastmail
          </h1>
          <p className="text-base leading-relaxed text-slate-600">
            Generates a single master <code className="font-mono text-sm text-slate-900">my-sports.ics</code> file
            from ESPN&apos;s public JSON API using only the Python 3.12 standard library, refreshed daily at
            6:00 AM ET via GitHub Actions.
          </p>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1 text-xs text-slate-500 tabular-nums">
            <span>4 repository files</span>
            <span aria-hidden="true">·</span>
            <span>{LEAGUES.length} team leagues + F1 Grand Prix only</span>
            <span aria-hidden="true">·</span>
            <span>{totalTeams} configured teams</span>
            <span aria-hidden="true">·</span>
            <span>12h calendar refresh interval</span>
          </div>
        </section>

        {/* Project Files Explorer */}
        <section id="files" className="scroll-mt-24 space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-slate-900">Project files</h2>
              <p className="mt-1 text-sm text-slate-600">
                Ready-to-commit files loaded directly from this repository.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => handleCopy(selectedFile.key, selectedFile.content)}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
              >
                {copiedKey === selectedFile.key ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                    <span className="text-emerald-700">Copied</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    Copy file
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => downloadTextFile(selectedFile.key, selectedFile.content)}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                Download
              </button>
            </div>
          </div>

          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
            <div
              role="tablist"
              aria-label="Repository files"
              className="flex overflow-x-auto border-b border-slate-200 bg-slate-50/80 px-2 pt-2 gap-1"
            >
              {files.map((file) => {
                const isActive = file.key === selectedFile.key;
                return (
                  <button
                    key={file.key}
                    type="button"
                    role="tab"
                    aria-selected={isActive}
                    onClick={() => setActiveFile(file.key)}
                    className={`rounded-t-md px-3.5 py-2 text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                      isActive
                        ? 'border border-b-0 border-slate-200 bg-white text-slate-900 -mb-px pb-[9px]'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    <span className="font-mono">{file.label}</span>
                  </button>
                );
              })}
            </div>

            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5 text-xs text-slate-500">
              <span className="font-mono truncate">{selectedFile.key}</span>
              <span className="whitespace-nowrap shrink-0">{selectedFile.subtitle}</span>
            </div>

            <pre className="max-h-[460px] overflow-auto bg-slate-950 p-5 text-[13px] leading-relaxed text-slate-100 font-mono">
              <code>{selectedFile.content}</code>
            </pre>
          </div>
        </section>

        {/* Config Builder */}
        <section id="config" className="scroll-mt-24 space-y-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h2 className="text-xl font-semibold tracking-tight text-slate-900">Customize config.json</h2>
              <p className="mt-1 text-sm text-slate-600">
                Add or remove ESPN team abbreviations. Changes update the live{' '}
                <code className="font-mono text-xs text-slate-900">config.json</code> tab above.
              </p>
            </div>
            <button
              type="button"
              onClick={handleResetConfig}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Reset defaults
            </button>
          </div>

          <div className="rounded-lg border border-slate-200 bg-white divide-y divide-slate-200">
            <div className="grid gap-4 p-5 sm:grid-cols-2 sm:items-center">
              <label className="space-y-1.5">
                <span className="block text-sm font-medium text-slate-900">Calendar name</span>
                <input
                  type="text"
                  value={config.calendar_name}
                  onChange={(e) => setConfig((prev) => ({ ...prev, calendar_name: e.target.value }))}
                  placeholder="My Sports"
                  className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-slate-400 focus:outline-none focus-visible:ring-2 focus-visible:ring-slate-900/10"
                />
              </label>

              <div className="flex items-center justify-between gap-4 sm:justify-end sm:pt-5">
                <div>
                  <div className="text-sm font-medium text-slate-900">Formula 1 Grand Prix</div>
                  <div className="text-xs text-slate-500">Main race only (no Practice, Qualifying, Sprint)</div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={config.series.f1}
                  onClick={() =>
                    setConfig((prev) => ({ ...prev, series: { ...prev.series, f1: !prev.series.f1 } }))
                  }
                  className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-900 ${
                    config.series.f1 ? 'bg-slate-900' : 'bg-slate-300'
                  }`}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                      config.series.f1 ? 'translate-x-6' : 'translate-x-1'
                    }`}
                  />
                </button>
              </div>
            </div>

            {LEAGUES.map((league) => {
              const teams = config.teams[league.key];
              return (
                <div
                  key={league.key}
                  className="grid gap-4 px-5 py-4 lg:grid-cols-[200px_1fr_240px] lg:items-center"
                >
                  <div>
                    <div className="text-sm font-semibold text-slate-900">{league.label}</div>
                    <div className="text-xs text-slate-500 tabular-nums">
                      {league.name} · {league.duration}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {teams.length === 0 ? (
                      <span className="text-xs text-slate-400">No teams followed</span>
                    ) : (
                      teams.map((team) => (
                        <button
                          key={team}
                          type="button"
                          onClick={() => handleRemoveTeam(league.key, team)}
                          title={`Remove ${team}`}
                          className="group inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 font-mono text-xs font-medium text-slate-800 hover:border-red-200 hover:bg-red-50 hover:text-red-700 transition-colors cursor-pointer"
                        >
                          {team}
                          <Trash2
                            className="h-3 w-3 text-slate-400 group-hover:text-red-600"
                            aria-hidden="true"
                          />
                        </button>
                      ))
                    )}
                  </div>

                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      handleAddTeam(league.key);
                    }}
                    className="flex items-center gap-2"
                  >
                    <input
                      type="text"
                      value={draftTeams[league.key]}
                      onChange={(e) =>
                        setDraftTeams((prev) => ({ ...prev, [league.key]: e.target.value }))
                      }
                      placeholder={`Add ${league.label} code`}
                      aria-label={`Add ${league.label} team abbreviation`}
                      className="min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-3 py-1.5 font-mono text-xs text-slate-900 uppercase placeholder:normal-case placeholder:font-sans focus:border-slate-400 focus:outline-none"
                    />
                    <button
                      type="submit"
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 transition-colors whitespace-nowrap shrink-0 cursor-pointer"
                    >
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      Add
                    </button>
                  </form>
                </div>
              );
            })}
          </div>
        </section>

        {/* Format & Setup */}
        <section id="setup" className="scroll-mt-24 grid gap-8 lg:grid-cols-2 lg:items-stretch">
          <div className="rounded-lg border border-slate-200 bg-white p-6 space-y-4">
            <h2 className="text-lg font-semibold tracking-tight text-slate-900">
              Event formatting preview
            </h2>
            <p className="text-sm text-slate-600">
              Titles stay clean and scannable with the broadcast network placed in{' '}
              <code className="font-mono text-xs text-slate-900">LOCATION</code> and full context in{' '}
              <code className="font-mono text-xs text-slate-900">DESCRIPTION</code>.
            </p>
            <div className="divide-y divide-slate-100 border-t border-slate-100 text-sm">
              <div className="grid grid-cols-[110px_1fr] gap-3 py-2.5">
                <span className="font-mono text-xs text-slate-500">SUMMARY</span>
                <span className="font-medium text-slate-900">NFL: KC @ BUF</span>
              </div>
              <div className="grid grid-cols-[110px_1fr] gap-3 py-2.5">
                <span className="font-mono text-xs text-slate-500">LOCATION</span>
                <span className="text-slate-700">CBS / Paramount+</span>
              </div>
              <div className="grid grid-cols-[110px_1fr] gap-3 py-2.5">
                <span className="font-mono text-xs text-slate-500">DESCRIPTION</span>
                <span className="whitespace-pre-line text-slate-700">
                  {'Kansas City Chiefs at Buffalo Bills\nVenue: Highmark Stadium (Orchard Park, NY)\nWatch: CBS / Paramount+'}
                </span>
              </div>
              <div className="grid grid-cols-[110px_1fr] gap-3 py-2.5">
                <span className="font-mono text-xs text-slate-500">UID</span>
                <span className="font-mono text-xs text-slate-600">nfl-401001@mysports</span>
              </div>
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-white p-6 space-y-4">
            <h2 className="text-lg font-semibold tracking-tight text-slate-900">
              Subscribe in Fastmail
            </h2>
            <ol className="space-y-3 text-sm leading-relaxed text-slate-700">
              <li className="grid grid-cols-[24px_1fr] gap-2">
                <span className="font-mono text-xs font-medium text-slate-400 pt-0.5 tabular-nums">1.</span>
                <span>
                  Push <code className="font-mono text-xs text-slate-900">config.json</code>,{' '}
                  <code className="font-mono text-xs text-slate-900">generate_ics.py</code>, and{' '}
                  <code className="font-mono text-xs text-slate-900">.github/workflows/update-calendar.yml</code> to
                  a public GitHub repository.
                </span>
              </li>
              <li className="grid grid-cols-[24px_1fr] gap-2">
                <span className="font-mono text-xs font-medium text-slate-400 pt-0.5 tabular-nums">2.</span>
                <span>
                  Open <strong>Actions → Update Sports Calendar → Run workflow</strong> to create{' '}
                  <code className="font-mono text-xs text-slate-900">my-sports.ics</code> immediately. It also runs
                  daily at <span className="font-mono text-xs tabular-nums">0 11 * * *</span> UTC (6:00 AM EST).
                </span>
              </li>
              <li className="grid grid-cols-[24px_1fr] gap-2">
                <span className="font-mono text-xs font-medium text-slate-400 pt-0.5 tabular-nums">3.</span>
                <span>
                  Open <code className="font-mono text-xs text-slate-900">my-sports.ics</code> on GitHub and click{' '}
                  <strong>Raw</strong> to copy the permanent <code className="font-mono text-xs text-slate-900">raw.githubusercontent.com</code> URL.
                </span>
              </li>
              <li className="grid grid-cols-[24px_1fr] gap-2">
                <span className="font-mono text-xs font-medium text-slate-400 pt-0.5 tabular-nums">4.</span>
                <span>
                  In Fastmail, open <strong>Settings → Calendars → Add subscription</strong>, paste the raw URL, and
                  save.
                </span>
              </li>
            </ol>
          </div>
        </section>

        {/* ESPN Abbreviation Lookup */}
        <section id="lookup" className="scroll-mt-24 space-y-4">
          <div>
            <h2 className="text-xl font-semibold tracking-tight text-slate-900">
              ESPN team abbreviation lookup
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Open any endpoint below and search for your team&apos;s{' '}
              <code className="font-mono text-xs text-slate-900">displayName</code> to verify its{' '}
              <code className="font-mono text-xs text-slate-900">abbreviation</code> (or numeric{' '}
              <code className="font-mono text-xs text-slate-900">id</code> for college teams that share codes).
            </p>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50/80 text-xs font-medium text-slate-600">
                <tr>
                  <th className="px-4 py-3">League</th>
                  <th className="px-4 py-3">Default duration</th>
                  <th className="px-4 py-3">Notes</th>
                  <th className="px-4 py-3 text-right">Directory endpoint</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {LEAGUES.map((league) => (
                  <tr key={league.key} className="hover:bg-slate-50/60 transition-colors">
                    <td className="px-4 py-3 font-medium text-slate-900 whitespace-nowrap">
                      {league.label}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
                      {league.duration}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">{league.note}</td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleCopy(`url-${league.key}`, league.directoryUrl)}
                          className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 transition-colors cursor-pointer"
                        >
                          {copiedKey === `url-${league.key}` ? (
                            <span className="text-emerald-700">Copied</span>
                          ) : (
                            'Copy URL'
                          )}
                        </button>
                        <a
                          href={league.directoryUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium text-slate-900 hover:bg-slate-100 transition-colors"
                        >
                          Open
                          <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </a>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-5 text-xs text-slate-500">
          <span>My Sports Calendar · Zero-dependency Python 3.12 generator</span>
          <span>RFC 5545 CRLF output · Fastmail Calendar subscription ready</span>
        </div>
      </footer>
    </div>
  );
}
