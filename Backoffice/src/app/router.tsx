import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from '@/components/layout/AppShell';
import { NAV_ITEMS } from '@/components/layout/navigation';
import { ComingSoon } from '@/components/shared/ComingSoon';
import { NotFound } from '@/components/shared/Forbidden';
import ActivatePage from '@/features/auth/pages/ActivatePage';
import ForgotPasswordPage from '@/features/auth/pages/ForgotPasswordPage';
import LoginPage from '@/features/auth/pages/LoginPage';
import ResetPasswordPage from '@/features/auth/pages/ResetPasswordPage';
import DashboardPage from '@/features/dashboard/pages/DashboardPage';
import InterventionsPage from '@/features/interventions/InterventionsPage';
import LeadsPage from '@/features/leads/LeadsPage';
import OfficesPage from '@/features/offices/OfficesPage';
import PartnersPage from '@/features/partners/PartnersPage';
import RedirectsPage from '@/features/redirects/RedirectsPage';
import SectorsPage from '@/features/sectors/SectorsPage';
import TeamPage from '@/features/team/TeamPage';
import SettingsPage from '@/features/settings/SettingsPage';
import ServicesPage from '@/features/services/ServicesPage';
import PageEditPage from '@/features/pages/PageEditPage';
import PagesListPage from '@/features/pages/PagesListPage';
import { DASHBOARD_PATH } from '@/lib/navigation';
import { RequireAuth, RequirePermission } from './guards';

const EXTRA_ROUTES = ['/profil', '/mot-de-passe', '/preferences'];

/** Table de routage : public, puis coque protégée. */
export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to={DASHBOARD_PATH} replace />} />
      <Route path="/connexion" element={<LoginPage />} />
      <Route path="/mot-de-passe-oublie" element={<ForgotPasswordPage />} />
      <Route path="/reinitialiser" element={<ResetPasswordPage />} />
      <Route path="/activer" element={<ActivatePage />} />

      <Route element={<RequireAuth />}>
        <Route element={<AppShell />}>
          {/* Tableau de bord : tout utilisateur authentifié ; les blocs sont
              filtrés par permission côté UI et côté serveur. */}
          <Route path={DASHBOARD_PATH} element={<DashboardPage />} />
          <Route
            path="/pages"
            element={
              <RequirePermission module="pages" action="view">
                <PagesListPage />
              </RequirePermission>
            }
          />
          <Route
            path="/pages/:id"
            element={
              <RequirePermission module="pages" action="view">
                <PageEditPage />
              </RequirePermission>
            }
          />
          <Route
            path="/demandes"
            element={
              <RequirePermission module="leads" action="view">
                <LeadsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/bureaux"
            element={
              <RequirePermission module="offices" action="view">
                <OfficesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/equipe"
            element={
              <RequirePermission module="team" action="view">
                <TeamPage />
              </RequirePermission>
            }
          />
          <Route
            path="/partenaires"
            element={
              <RequirePermission module="pages" action="view">
                <PartnersPage />
              </RequirePermission>
            }
          />
          <Route
            path="/secteurs"
            element={
              <RequirePermission module="pages" action="view">
                <SectorsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/interventions"
            element={
              <RequirePermission module="pages" action="view">
                <InterventionsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/services"
            element={
              <RequirePermission module="tree" action="view">
                <ServicesPage />
              </RequirePermission>
            }
          />
          <Route
            path="/parametres"
            element={
              <RequirePermission module="settings" action="view">
                <SettingsPage />
              </RequirePermission>
            }
          />
          <Route
            path="/redirections"
            element={
              <RequirePermission module="seo" action="view">
                <RedirectsPage />
              </RequirePermission>
            }
          />
          {NAV_ITEMS.filter(
            (item) =>
              item.path !== DASHBOARD_PATH &&
              item.path !== '/pages' &&
              item.path !== '/demandes' &&
              item.path !== '/bureaux' &&
              item.path !== '/equipe' &&
              item.path !== '/partenaires' &&
              item.path !== '/secteurs' &&
              item.path !== '/services' &&
              item.path !== '/interventions' &&
              item.path !== '/parametres' &&
              item.path !== '/redirections',
          ).map((item) => (
            <Route
              key={item.path}
              path={item.path}
              element={
                item.permission ? (
                  <RequirePermission module={item.permission.module} action={item.permission.action}>
                    <ComingSoon />
                  </RequirePermission>
                ) : (
                  <ComingSoon />
                )
              }
            />
          ))}
          {EXTRA_ROUTES.map((path) => (
            <Route key={path} path={path} element={<ComingSoon />} />
          ))}
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
