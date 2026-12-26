// @ts-nocheck
import { MelodiStore } from '/static/base/melodiJS/index.js';

const API_BASE = '/api/melodi_invoicing';

function unwrapData(res: any, fallback: any = []): any {
  if (!res) return fallback;
  if (typeof res === 'object' && 'data' in res && res.data !== undefined) return res.data;
  return res;
}

function extractError(err: any, fallback: string): string {
  return err?.data?.error?.message || err?.response?.error?.message || err?.message || fallback;
}

export const store = new MelodiStore({
  state: {
    activeTab: 'all', // all | draft | issued | paid | cancelled
    stats: { total: 0, draft: 0, issued: 0, paid: 0, total_billed: 0, total_collected: 0, total_due: 0 },
    items: [] as any[],
    total: 0,
    page: 1,
    perPage: 20,
    search: '',
    sourceModuleFilter: '',
    loading: false,
    saving: false,
    error: null as string | null,
  },

  mutations: {
    SET_TAB(state, tab: string) {
      state.activeTab = ['all', 'draft', 'issued', 'paid', 'cancelled'].includes(tab) ? tab : 'all';
      state.page = 1;
    },
    SET_STATS(state, stats: any) {
      state.stats = {
        total: Number(stats?.total || 0),
        draft: Number(stats?.draft || 0),
        issued: Number(stats?.issued || 0),
        paid: Number(stats?.paid || 0),
        total_billed: Number(stats?.total_billed || 0),
        total_collected: Number(stats?.total_collected || 0),
        total_due: Number(stats?.total_due || 0),
      };
    },
    SET_ITEMS(state, payload: any) {
      const items = Array.isArray(payload) ? payload : payload?.items;
      state.items = Array.isArray(items) ? items : [];
      state.total = Number(Array.isArray(payload) ? state.items.length : (payload?.total ?? state.items.length));
    },
    SET_PAGE(state, page: number) {
      state.page = Math.max(1, Number(page) || 1);
    },
    SET_PER_PAGE(state, perPage: number) {
      state.perPage = Math.max(1, Number(perPage) || 20);
      state.page = 1;
    },
    SET_SEARCH(state, val: string) {
      state.search = val || '';
      state.page = 1;
    },
    SET_SOURCE_FILTER(state, val: string) {
      state.sourceModuleFilter = val || '';
      state.page = 1;
    },
    SET_LOADING(state, flag: boolean) {
      state.loading = Boolean(flag);
    },
    SET_SAVING(state, flag: boolean) {
      state.saving = Boolean(flag);
    },
    SET_ERROR(state, err: string | null) {
      state.error = err;
    },
  },

  actions: {
    async fetchAll({ state, commit }: any) {
      const api = (window as any).melodi?.api;
      if (!api) return;
      commit('SET_LOADING', true);
      commit('SET_ERROR', null);
      try {
        const limit = state.perPage || 20;
        const offset = Math.max(0, ((state.page || 1) - 1) * limit);
        const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
        if (state.activeTab !== 'all') params.set('status', state.activeTab);
        if (state.search.trim()) params.set('search', state.search.trim());
        if (state.sourceModuleFilter.trim()) params.set('source_module', state.sourceModuleFilter.trim());

        const statsQs = state.sourceModuleFilter.trim()
          ? `?source_module=${encodeURIComponent(state.sourceModuleFilter.trim())}`
          : '';

        const [statsRes, listRes] = await Promise.all([
          api.get(`${API_BASE}/stats${statsQs}`, { notifyOnError: false }),
          api.get(`${API_BASE}/invoices?${params.toString()}`, { notifyOnError: false }),
        ]);
        commit('SET_STATS', unwrapData(statsRes, {}));
        const items = unwrapData(listRes, []);
        commit('SET_ITEMS', { items, total: listRes?.meta?.total ?? items.length });
      } catch (err: any) {
        commit('SET_ERROR', extractError(err, 'Erreur lors du chargement des factures.'));
      } finally {
        commit('SET_LOADING', false);
      }
    },

    async createInvoice({ commit, dispatch }: any, { payload, successMessage }: any) {
      const api = (window as any).melodi?.api;
      if (!api) return false;
      commit('SET_SAVING', true);
      commit('SET_ERROR', null);
      try {
        await api.post(`${API_BASE}/invoices`, payload, { notifyOnSuccess: successMessage });
        await dispatch('fetchAll');
        return true;
      } catch (err: any) {
        commit('SET_ERROR', extractError(err, 'Création impossible.'));
        return false;
      } finally {
        commit('SET_SAVING', false);
      }
    },

    async runLifecycleAction({ commit, dispatch }: any, { action, payload, successMessage }: any) {
      const api = (window as any).melodi?.api;
      if (!api) return false;
      commit('SET_ERROR', null);
      try {
        await api.post(`${API_BASE}/invoices/${action}`, payload, { notifyOnSuccess: successMessage });
        await dispatch('fetchAll');
        return true;
      } catch (err: any) {
        commit('SET_ERROR', extractError(err, 'Action impossible.'));
        return false;
      }
    },

    async deleteInvoice({ commit, dispatch }: any, { id, successMessage }: any) {
      const api = (window as any).melodi?.api;
      if (!api) return false;
      commit('SET_ERROR', null);
      try {
        await api.delete(`${API_BASE}/invoices/${encodeURIComponent(id)}`, { notifyOnSuccess: successMessage });
        await dispatch('fetchAll');
        return true;
      } catch (err: any) {
        commit('SET_ERROR', extractError(err, 'Suppression impossible.'));
        return false;
      }
    },
  },
});
