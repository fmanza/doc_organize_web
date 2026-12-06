import type { ComponentType } from 'react';
import { createBrowserRouter, Navigate, type RouteObject } from 'react-router';

import { RequireAccess, RequireAuth } from '../features/auth/guards';
import { LoginPage } from '../features/auth/LoginPage';
import { HomePage } from '../features/health/HomePage';
import { loadFeatureMessages } from '../i18n';
import { Layout } from './Layout';
import { NotFoundPage } from './NotFoundPage';

/** Ruta lazy: descarga el código de la pantalla y, la primera vez, las traducciones de `features.json`. */
function page(load: () => Promise<ComponentType>): Pick<RouteObject, 'lazy'> {
  return {
    lazy: async () => {
      const [Component] = await Promise.all([load(), loadFeatureMessages()]);
      return { Component };
    },
  };
}

// `/login` queda fuera del layout; el resto exige sesión. Las secciones de cada fase se añaden como hijas de Layout
// con `page()` para dividir el bundle.
export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        path: '/',
        element: <Layout />,
        children: [
          { index: true, element: <HomePage /> },
          {
            path: 'account/password',
            ...page(async () => (await import('../features/auth/ChangePasswordPage')).ChangePasswordPage),
          },
          {
            path: 'account/sessions',
            ...page(async () => (await import('../features/admin/SessionsPage')).SessionsPage),
          },
          {
            path: 'locations',
            ...page(async () => (await import('../features/locations/LocationsPage')).LocationsPage),
          },
          {
            path: 'locations/:locationId',
            ...page(
              async () => (await import('../features/locations/LocationDetailPage')).LocationDetailPage,
            ),
          },
          {
            path: 'projects',
            ...page(async () => (await import('../features/projects/ProjectsPage')).ProjectsPage),
          },
          {
            path: 'projects/:projectId',
            ...page(async () => (await import('../features/projects/ProjectDetailPage')).ProjectDetailPage),
          },
          {
            path: 'projects/:projectId/scan',
            ...page(async () => (await import('../features/scan/ScanPage')).ScanPage),
          },
          {
            path: 'projects/:projectId/scan-errors',
            ...page(async () => (await import('../features/scan/ScanErrorsPage')).ScanErrorsPage),
          },
          {
            path: 'projects/:projectId/documents',
            ...page(async () => (await import('../features/documents/DocumentsPage')).DocumentsPage),
          },
          {
            path: 'projects/:projectId/documents/view',
            ...page(
              async () => (await import('../features/documents/DocumentViewerPage')).DocumentViewerPage,
            ),
          },
          {
            path: 'projects/:projectId/duplicates',
            ...page(async () => (await import('../features/duplicates/DuplicatesPage')).DuplicatesPage),
          },
          {
            path: 'projects/:projectId/context',
            ...page(async () => (await import('../features/context/ContextPage')).ContextPage),
          },
          {
            path: 'projects/:projectId/context/quality',
            ...page(async () => (await import('../features/context/QualityPage')).QualityPage),
          },
          {
            path: 'projects/:projectId/context/review',
            ...page(async () => (await import('../features/context/ReviewPage')).ReviewPage),
          },
          {
            path: 'projects/:projectId/context/site',
            ...page(async () => (await import('../features/context/SiteViewerPage')).SiteViewerPage),
          },
          {
            path: 'projects/:projectId/search',
            ...page(async () => (await import('../features/documents/ContentSearchPage')).ContentSearchPage),
          },
          {
            path: 'projects/:projectId/chat',
            ...page(async () => (await import('../features/chat/ChatPage')).ChatPage),
          },
          {
            path: 'projects/:projectId/assistants',
            ...page(async () => (await import('../features/assistants/AssistantsPage')).AssistantsPage),
          },
          { path: 'runs', ...page(async () => (await import('../features/runs/RunsPage')).RunsPage) },
          {
            path: 'runs/:runId',
            ...page(async () => (await import('../features/runs/RunDetailPage')).RunDetailPage),
          },
          {
            path: 'runs/:runId/errors',
            ...page(async () => (await import('../features/scan/ScanErrorsPage')).ScanErrorsPage),
          },
          {
            path: 'admin',
            children: [
              {
                element: <RequireAccess instance />,
                children: [
                  {
                    path: 'tenants',
                    ...page(async () => (await import('../features/admin/TenantsPage')).TenantsPage),
                  },
                  {
                    path: 'settings',
                    ...page(async () => (await import('../features/admin/SettingsPage')).SettingsPage),
                  },
                  {
                    path: 'info',
                    ...page(async () => (await import('../features/admin/InfoPage')).InfoPage),
                  },
                  {
                    path: 'diagnostics',
                    ...page(async () => (await import('../features/admin/DiagnosticsPage')).DiagnosticsPage),
                  },
                  {
                    path: 'ai/settings',
                    ...page(async () => (await import('../features/admin/AiSettingsPage')).AiSettingsPage),
                  },
                  {
                    path: 'ai/parameters',
                    ...page(
                      async () => (await import('../features/admin/AiParametersPage')).AiParametersPage,
                    ),
                  },
                  {
                    path: 'ai/usage',
                    ...page(async () => (await import('../features/admin/AiUsagePage')).AiUsagePage),
                  },
                  // URLs de 1.5 y anteriores (marcadores y enlaces de la documentación), W1.
                  { path: 'ai-settings', element: <Navigate to="/admin/ai/settings" replace /> },
                  { path: 'ai-usage', element: <Navigate to="/admin/ai/usage" replace /> },
                ],
              },
              {
                element: <RequireAccess permission="users.manage" />,
                children: [
                  {
                    path: 'users',
                    ...page(async () => (await import('../features/admin/UsersPage')).UsersPage),
                  },
                  {
                    path: 'sessions',
                    ...page(async () => (await import('../features/admin/SessionsPage')).SessionsPage),
                  },
                ],
              },
              {
                element: <RequireAccess permission="roles.manage" />,
                children: [
                  {
                    path: 'roles',
                    ...page(async () => (await import('../features/admin/RolesPage')).RolesPage),
                  },
                ],
              },
              {
                element: <RequireAccess permission="audit.read" />,
                children: [
                  {
                    path: 'audit',
                    ...page(async () => (await import('../features/admin/AuditPage')).AuditPage),
                  },
                ],
              },
              {
                element: <RequireAccess permission="templates.manage" />,
                children: [
                  {
                    path: 'taxonomy-templates',
                    ...page(
                      async () =>
                        (await import('../features/admin/TaxonomyTemplatesPage')).TaxonomyTemplatesPage,
                    ),
                  },
                ],
              },
            ],
          },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
];

export const router = createBrowserRouter(routes);
