"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import {
  Settings as SettingsIcon,
  Cable,
  ArrowRight,
  ShieldCheck,
  RefreshCw,
  FolderLock,
  Trash2,
} from "lucide-react";

import DashboardSectionHeader from "@/app/components/ui/navigation/DashboardSectionHeader";
import { PRODUCT_NAME } from "@/lib/domain/brand";

type FilePermissionEntry = {
  path: string;
  scope: string;
  operations: string[];
  decision: "always_allow" | "always_deny";
  updatedAt: string;
};

type UpdateState = {
  supported: boolean;
  status: string;
  availableVersion: string | null;
  downloadedVersion: string | null;
  lastError: string | null;
};

const containerVariants = {
  hidden: {},
  show: {
    transition: { staggerChildren: 0.08, delayChildren: 0.15 },
  },
};

const cardVariants = {
  hidden: { opacity: 0, y: 24, scale: 0.97 },
  show: {
    opacity: 1,
    y: 0,
    scale: 1,
    transition: { type: "spring" as const, stiffness: 320, damping: 28, mass: 0.8 },
  },
};

type SettingsSection = {
  title: string;
  href: string;
  icon: React.ReactNode;
  desc: string;
  accent: string;
  accentBg: string;
  glowColor: string;
};

const emptySubscribe = () => () => undefined;

export default function SettingsPage() {
  const isDesktop = useSyncExternalStore(
    emptySubscribe,
    () => Boolean(typeof window !== "undefined" && window.electron?.isElectron),
    () => false,
  );
  const [updateState, setUpdateState] = useState<UpdateState | null>(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [updateMessage, setUpdateMessage] = useState<string | null>(null);
  const [permissions, setPermissions] = useState<FilePermissionEntry[]>([]);
  const [permissionsError, setPermissionsError] = useState<string | null>(null);

  useEffect(() => {
    const electron = typeof window !== "undefined" ? window.electron : undefined;
    if (!electron?.isElectron) return;
    let cancelled = false;

    if (electron.updater?.status) {
      void electron.updater
        .status()
        .then((status) => {
          if (!cancelled) setUpdateState(status);
        })
        .catch(() => undefined);
    }

    if (electron.fileAccess?.listPermissions) {
      void electron.fileAccess
        .listPermissions()
        .then((result) => {
          if (!cancelled && result?.success) {
            setPermissions(result.permissions);
          }
        })
        .catch((err) => {
          if (!cancelled) {
            setPermissionsError(
              err instanceof Error ? err.message : "Could not load file access rules.",
            );
          }
        });
    }

    return () => {
      cancelled = true;
    };
  }, []);

  const handleCheckUpdates = async () => {
    const updater = window.electron?.updater;
    if (!updater?.checkForUpdates) return;
    setCheckingUpdate(true);
    setUpdateMessage(null);
    try {
      const result = await updater.checkForUpdates();
      if (updater.status) {
        setUpdateState(await updater.status());
      }
      if (!result.ok) {
        setUpdateMessage(result.error || "Update check failed.");
      } else if (result.status === "up-to-date") {
        setUpdateMessage("You are on the latest version.");
      } else if (result.status === "available") {
        setUpdateMessage("An update is available.");
      } else if (result.status === "downloaded") {
        setUpdateMessage("Update downloaded. Restart to install.");
      }
    } catch (err) {
      setUpdateMessage(err instanceof Error ? err.message : "Update check failed.");
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleRevokePermission = async (entry: FilePermissionEntry) => {
    const fileAccess = window.electron?.fileAccess;
    if (!fileAccess?.revoke) return;
    setPermissionsError(null);
    try {
      await fileAccess.revoke(entry.path, entry.scope);
      const refreshed = await fileAccess.listPermissions();
      if (refreshed?.success) setPermissions(refreshed.permissions);
    } catch (err) {
      setPermissionsError(err instanceof Error ? err.message : "Could not revoke permission.");
    }
  };

  const sections: SettingsSection[] = [
    {
      title: "Providers",
      href: "/dashboard/settings/providers",
      icon: <Cable size={20} />,
      desc: "Configure LLM, embedding, and local runtime providers.",
      accent: "text-info",
      accentBg: "bg-info/10 border-info/20",
      glowColor: "group-hover:shadow-[0_0_24px_-4px_rgba(var(--info),0.35)]",
    },
    {
      title: "DeepSpace Runtime",
      href: "/dashboard/settings/deepspace",
      icon: <ShieldCheck size={20} />,
      desc: "Review the agent runtime: sandbox cage, approvals, and parallel tool budget.",
      accent: "text-emerald-400",
      accentBg: "bg-emerald-500/10 border-emerald-500/20",
      glowColor: "group-hover:shadow-[0_0_24px_-4px_rgba(16,185,129,0.35)]",
    },
  ];

  return (
    <div className="w-full space-y-8">
      <motion.div
        initial={{ opacity: 0, y: -10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: "easeOut" }}
      >
        <DashboardSectionHeader
          title="Settings"
          subtitle="Personal And Workspace Preferences"
          icon={SettingsIcon}
          accentClassName="bg-slate-500 text-slate-500"
          accentGlowClassName="shadow-[0_0_20px_rgba(100,116,139,0.4)]"
          backHref="/dashboard/deepspace"
          backLabel="Back To DeepSpace"
        />
      </motion.div>

      <motion.div
        className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3"
        variants={containerVariants}
        initial="hidden"
        animate="show"
      >
        {sections.map((section) => {
          const cardClassName = `settings-card group relative flex h-full min-h-[10rem] cursor-pointer flex-col gap-4 rounded-[1.25rem] p-6 transition-all duration-300`;
          const cardContent = (
            <div className="relative z-[1] flex h-full w-full flex-col">
              <div className="flex items-start justify-between">
                <div
                  className={`settings-icon-glow flex h-10 w-10 items-center justify-center rounded-xl border ${section.accentBg} ${section.accent} ${section.glowColor} transition-all`}
                >
                  {section.icon}
                </div>
                <div className="text-muted-foreground/30 group-hover:text-primary transition-colors">
                  <ArrowRight size={16} />
                </div>
              </div>
              <div className="mt-4">
                <h3 className="text-foreground mb-1 text-base font-black tracking-tight">
                  {section.title}
                </h3>
                <p className="text-muted-foreground text-xs leading-relaxed font-medium">
                  {section.desc}
                </p>
              </div>
              <div className="text-primary mt-auto pt-4 text-[10px] font-bold tracking-[0.2em] uppercase opacity-0 transition-opacity duration-300 group-hover:opacity-100">
                Configure Now
              </div>
            </div>
          );

          return (
            <motion.div
              key={section.title}
              variants={cardVariants}
              className="h-full rounded-[1.25rem]"
            >
              <Link href={section.href} className={cardClassName}>
                {cardContent}
              </Link>
            </motion.div>
          );
        })}
      </motion.div>

      {/* Desktop Controls: Auto-Updater & File Access Permissions */}
      {isDesktop && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.25 }}
          className="grid grid-cols-1 gap-4 lg:grid-cols-2"
        >
          <div className="settings-card rounded-[1.25rem] p-5">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <RefreshCw size={16} className="text-primary" />
                <h3 className="text-foreground text-sm font-bold">Desktop Updates</h3>
              </div>
              <button
                type="button"
                onClick={handleCheckUpdates}
                disabled={checkingUpdate || !updateState?.supported}
                className="border-border hover:bg-muted/40 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50"
              >
                {checkingUpdate ? "Checking..." : "Check for Updates"}
              </button>
            </div>
            <p className="text-muted-foreground mt-2 text-xs">
              Status:{" "}
              <span className="text-foreground font-mono">{updateState?.status ?? "unknown"}</span>
              {updateState?.availableVersion ? ` (v${updateState.availableVersion})` : ""}
            </p>
            {(updateMessage || updateState?.lastError) && (
              <p className="text-muted-foreground mt-1 text-xs">
                {updateMessage || updateState?.lastError}
              </p>
            )}
          </div>

          <div className="settings-card rounded-[1.25rem] p-5">
            <div className="flex items-center gap-2.5">
              <FolderLock size={16} className="text-emerald-400" />
              <h3 className="text-foreground text-sm font-bold">File Access Permissions</h3>
            </div>
            {permissionsError && <p className="mt-2 text-xs text-red-400">{permissionsError}</p>}
            {permissions.length === 0 ? (
              <p className="text-muted-foreground mt-2 text-xs">
                No custom saved file access rules. Workspace and home defaults apply.
              </p>
            ) : (
              <ul className="mt-3 space-y-2">
                {permissions.map((entry) => (
                  <li
                    key={`${entry.scope}:${entry.path}`}
                    className="flex items-center justify-between gap-2 rounded-lg border border-white/10 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-mono">{entry.path}</div>
                      <div className="text-muted-foreground">
                        {entry.scope} · {entry.decision} · {entry.operations.join(", ")}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleRevokePermission(entry)}
                      aria-label={`Revoke access for ${entry.path}`}
                      className="text-muted-foreground hover:text-red-400"
                    >
                      <Trash2 size={14} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </motion.div>
      )}

      {/* About & Version with Developer Mode unlock */}
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.3 }}
        className="text-muted-foreground flex items-center justify-between border-t border-white/5 pt-6 text-xs"
      >
        <span className="font-medium text-slate-500">{PRODUCT_NAME} Desktop</span>
        <button
          type="button"
          onClick={async () => {
            const currentClicks = Number(sessionStorage.getItem("dev_clicks") || "0") + 1;
            sessionStorage.setItem("dev_clicks", String(currentClicks));
            if (currentClicks >= 5) {
              sessionStorage.removeItem("dev_clicks");
              await window.electron?.window?.unlockDevTools?.();
              await window.electron?.window?.toggleDevTools?.();
            }
          }}
          className="cursor-pointer font-mono text-slate-500 transition-colors select-none hover:text-slate-400"
        >
          v1.0.2
        </button>
      </motion.div>
    </div>
  );
}
