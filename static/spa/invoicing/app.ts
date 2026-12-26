// @ts-nocheck
import { createApp } from '/static/base/melodiJS/index.js';
import { store } from './store.js';
import { router } from './router.js';

function loadLabels(): Record<string, string> {
  const el = document.getElementById('melodi-invoicing-i18n');
  if (!el) return {};
  try {
    return JSON.parse(el.textContent || '{}');
  } catch (_err) {
    return {};
  }
}

function iconUrl(name: string, fill?: string): string {
  const fn = (window as any)._url;
  if (typeof fn === 'function') return fn('icons', fill ? { name, fill } : { name });
  const q = new URLSearchParams({ name });
  if (fill) q.set('fill', fill);
  return `/static_base_icons?${q.toString()}`;
}

function mountInvoicingSpa() {
  const host = document.getElementById('melodi-invoicing-app');
  if (!host) return;

  const labels = loadLabels();
  let searchTimer: any = null;

  const app = createApp({
    store,
    router,
    data() {
      return {
        labels,
        modalOpen: false,
        form: {
          invoice_type: 'customer_invoice',
          partner_name: '',
          partner_email: '',
          currency_code: 'XAF',
          auto_issue: false,
          lines: [{ description: '', quantity: 1, unit_price: 0, tax_rate: 0 }],
        },
      };
    },
    computed: {
      estimatedTotal(): number {
        return (this.form.lines || []).reduce((acc: number, ln: any) => {
          const ht = Number(ln.quantity || 0) * Number(ln.unit_price || 0);
          const tax = ht * (Number(ln.tax_rate || 0) / 100);
          return acc + ht + tax;
        }, 0);
      },
    },
    template: `
      <div>
        <div class="d-flex flex-column flex-md-row justify-content-between align-items-stretch align-items-md-center gap-3 mb-3">
          <div>
            <h1 class="h4 fw-bold mb-1">[[ labels.title ]]</h1>
            <p class="text-muted small mb-0">[[ labels.subtitle ]]</p>
          </div>
          <div class="d-flex flex-column flex-sm-row gap-2">
            <button type="button" class="ds-btn ds-btn-secondary ds-btn-sm" :disabled="$store.state.loading" @click="$store.dispatch('fetchAll')">
              <img :src="icon('refresh')" alt="" width="16" height="16">
              <span>[[ labels.refresh ]]</span>
            </button>
            <button type="button" class="ds-btn ds-btn-primary ds-btn-sm" @click="openCreate">
              <img :src="icon('add', 'white')" alt="" width="16" height="16">
              <span>[[ labels.newInvoice ]]</span>
            </button>
          </div>
        </div>

        <div v-if="$store.state.error" class="ds-alert ds-alert-danger mb-3 d-flex justify-content-between align-items-center">
          <span>[[ $store.state.error ]]</span>
          <button type="button" class="ds-close-btn" @click="$store.commit('SET_ERROR', null)">✕</button>
        </div>

        <!-- KPIs -->
        <div class="row g-2 g-md-3 mb-3">
          <div class="col-6 col-md-3">
            <div class="inv-kpi-card">
              <div class="inv-kpi-icon"><img :src="icon('receipt_long', '#4f46e5')" alt="" width="20" height="20"></div>
              <div>
                <div class="inv-kpi-value">[[ $store.state.stats.total ]]</div>
                <div class="inv-kpi-label">[[ labels.kpiTotal ]]</div>
              </div>
            </div>
          </div>
          <div class="col-6 col-md-3">
            <div class="inv-kpi-card">
              <div class="inv-kpi-icon"><img :src="icon('payments', '#4f46e5')" alt="" width="20" height="20"></div>
              <div>
                <div class="inv-kpi-value">[[ $store.state.stats.total_billed ]]</div>
                <div class="inv-kpi-label">[[ labels.kpiBilled ]]</div>
              </div>
            </div>
          </div>
          <div class="col-6 col-md-3">
            <div class="inv-kpi-card">
              <div class="inv-kpi-icon"><img :src="icon('check_circle', '#10b981')" alt="" width="20" height="20"></div>
              <div>
                <div class="inv-kpi-value">[[ $store.state.stats.total_collected ]]</div>
                <div class="inv-kpi-label">[[ labels.kpiCollected ]]</div>
              </div>
            </div>
          </div>
          <div class="col-6 col-md-3">
            <div class="inv-kpi-card">
              <div class="inv-kpi-icon"><img :src="icon('schedule', '#f59e0b')" alt="" width="20" height="20"></div>
              <div>
                <div class="inv-kpi-value">[[ $store.state.stats.total_due ]]</div>
                <div class="inv-kpi-label">[[ labels.kpiDue ]]</div>
              </div>
            </div>
          </div>
        </div>

        <!-- Filtres -->
        <div class="ds-card p-3 mb-3">
          <div class="inv-tabs-scroll mb-3">
            <button type="button" class="ds-btn ds-btn-sm inv-tab-btn" :class="$store.state.activeTab === 'all' ? 'ds-btn-primary' : 'ds-btn-secondary'" @click="setTab('all')">[[ labels.tabAll ]]</button>
            <button type="button" class="ds-btn ds-btn-sm inv-tab-btn" :class="$store.state.activeTab === 'draft' ? 'ds-btn-primary' : 'ds-btn-secondary'" @click="setTab('draft')">[[ labels.tabDraft ]]</button>
            <button type="button" class="ds-btn ds-btn-sm inv-tab-btn" :class="$store.state.activeTab === 'issued' ? 'ds-btn-primary' : 'ds-btn-secondary'" @click="setTab('issued')">[[ labels.tabIssued ]]</button>
            <button type="button" class="ds-btn ds-btn-sm inv-tab-btn" :class="$store.state.activeTab === 'paid' ? 'ds-btn-primary' : 'ds-btn-secondary'" @click="setTab('paid')">[[ labels.tabPaid ]]</button>
            <button type="button" class="ds-btn ds-btn-sm inv-tab-btn" :class="$store.state.activeTab === 'cancelled' ? 'ds-btn-primary' : 'ds-btn-secondary'" @click="setTab('cancelled')">[[ labels.tabCancelled ]]</button>
          </div>
          <div class="row g-2">
            <div class="col-12 col-md-7">
              <input type="search" class="ds-input w-100" :value="$store.state.search" :placeholder="labels.searchPlaceholder" @input="onSearch($event.target.value)" />
            </div>
            <div class="col-12 col-md-5">
              <input type="text" class="ds-input w-100" :value="$store.state.sourceModuleFilter" :placeholder="labels.filterSourcePlaceholder" @input="onSourceFilter($event.target.value)" />
            </div>
          </div>
        </div>

        <div v-if="$store.state.loading" class="ds-card p-3">
          <div class="ds-skeleton-line mb-2" style="height: 44px;"></div>
          <div class="ds-skeleton-line" style="height: 44px;"></div>
        </div>

        <div v-else-if="$store.state.items.length === 0" class="ds-card p-4 text-center">
          <h2 class="h6 fw-bold mb-1">[[ labels.emptyTitle ]]</h2>
          <p class="text-muted small mb-0">[[ labels.emptyDesc ]]</p>
        </div>

        <div v-else class="ds-card p-0 overflow-hidden">
          <div class="table-responsive">
            <table class="ds-table w-100 mb-0">
              <thead>
                <tr>
                  <th>[[ labels.colNumber ]]</th>
                  <th>[[ labels.colPartner ]]</th>
                  <th>[[ labels.colTotal ]]</th>
                  <th class="d-none d-sm-table-cell">[[ labels.colDue ]]</th>
                  <th class="d-none d-md-table-cell">[[ labels.colSource ]]</th>
                  <th>[[ labels.colStatus ]]</th>
                  <th class="text-end">[[ labels.colActions ]]</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="inv in $store.state.items" :key="inv.id">
                  <td>
                    <span class="ds-badge ds-badge-neutral inv-code-chip">[[ inv.invoice_number ]]</span>
                    <div v-if="inv.source_reference" class="small text-muted">[[ inv.source_reference ]]</div>
                  </td>
                  <td class="fw-semibold">[[ inv.partner_name ]]</td>
                  <td class="fw-semibold">[[ inv.total_ttc ]] [[ inv.currency_code ]]</td>
                  <td class="d-none d-sm-table-cell">[[ inv.amount_due ]] [[ inv.currency_code ]]</td>
                  <td class="d-none d-md-table-cell">
                    <a v-if="inv.source_url" :href="inv.source_url" class="ds-badge ds-badge-info ds-badge-pill text-decoration-none">[[ inv.source_module ]]</a>
                    <span v-else class="ds-badge ds-badge-info ds-badge-pill">[[ inv.source_module ]]</span>
                  </td>
                  <td><span class="ds-badge ds-badge-pill" :class="statusBadge(inv.status)">[[ statusLabel(inv.status) ]]</span></td>
                  <td class="text-end text-nowrap">
                    <button v-if="inv.status === 'draft'" type="button" class="ds-btn ds-btn-outline ds-btn-sm" @click="onIssue(inv.id)">[[ labels.actionIssue ]]</button>
                    <button v-if="inv.status === 'issued' || inv.status === 'partially_paid'" type="button" class="ds-btn ds-btn-primary ds-btn-sm" @click="onPay(inv)">[[ labels.actionPay ]]</button>
                    <button v-if="inv.status === 'draft' || inv.status === 'cancelled'" type="button" class="ds-btn ds-btn-ghost ds-btn-sm" @click="onDelete(inv.id)">
                      <img :src="icon('delete', '#dc2626')" alt="" width="16" height="16">
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="px-3 pb-3">
            <ds-pagination
              :page="$store.state.page"
              :per-page="$store.state.perPage"
              :total="$store.state.total"
              @page-change="onPageChange($event.detail.page)"
              @per-page-change="onPerPageChange($event.detail.perPage)"
            ></ds-pagination>
          </div>
        </div>

        <!-- MODALE CRÉATION FACTURE -->
        <div v-if="modalOpen" class="inv-modal-backdrop" @click.self="modalOpen = false">
          <div class="inv-modal-dialog">
            <div class="d-flex justify-content-between align-items-center mb-3">
              <h2 class="h5 fw-bold mb-0">[[ labels.newInvoice ]]</h2>
              <button type="button" class="ds-close-btn" @click="modalOpen = false">✕</button>
            </div>
            <form @submit.prevent="submitCreate" class="row g-3">
              <div class="col-12 col-sm-6">
                <label class="ds-label mb-1">[[ labels.fieldType ]]</label>
                <select class="ds-input w-100" v-model="form.invoice_type">
                  <option value="customer_invoice">[[ labels.typeCustomer ]]</option>
                  <option value="supplier_bill">[[ labels.typeSupplier ]]</option>
                  <option value="credit_note">[[ labels.typeCredit ]]</option>
                </select>
              </div>
              <div class="col-12 col-sm-6">
                <label class="ds-label mb-1">[[ labels.fieldCurrency ]]</label>
                <input type="text" maxlength="3" class="ds-input w-100" v-model="form.currency_code" />
              </div>
              <div class="col-12 col-sm-7">
                <label class="ds-label mb-1">[[ labels.fieldPartnerName ]] *</label>
                <input type="text" class="ds-input w-100" v-model="form.partner_name" required />
              </div>
              <div class="col-12 col-sm-5">
                <label class="ds-label mb-1">[[ labels.fieldPartnerEmail ]]</label>
                <input type="email" class="ds-input w-100" v-model="form.partner_email" />
              </div>

              <div class="col-12">
                <div class="d-flex justify-content-between align-items-center mb-2">
                  <label class="ds-label mb-0">[[ labels.fieldLines ]]</label>
                  <button type="button" class="ds-btn ds-btn-outline ds-btn-sm" @click="addLine">+ [[ labels.addLine ]]</button>
                </div>
                <div v-for="(ln, idx) in form.lines" :key="idx" class="row g-2 mb-2 align-items-end">
                  <div class="col-12 col-sm-5">
                    <input type="text" class="ds-input w-100" :value="ln.description" @input="updateLine(idx, 'description', $event.target.value)" :placeholder="labels.lineDesc" required />
                  </div>
                  <div class="col-4 col-sm-2">
                    <input type="number" step="any" min="0.01" class="ds-input w-100" :value="ln.quantity" @input="updateLine(idx, 'quantity', $event.target.value)" :placeholder="labels.lineQty" required />
                  </div>
                  <div class="col-4 col-sm-2">
                    <input type="number" step="any" min="0" class="ds-input w-100" :value="ln.unit_price" @input="updateLine(idx, 'unit_price', $event.target.value)" :placeholder="labels.linePrice" required />
                  </div>
                  <div class="col-3 col-sm-2">
                    <input type="number" step="any" min="0" class="ds-input w-100" :value="ln.tax_rate" @input="updateLine(idx, 'tax_rate', $event.target.value)" :placeholder="labels.lineTax" />
                  </div>
                  <div class="col-1">
                    <button v-if="form.lines.length > 1" type="button" class="ds-btn ds-btn-ghost ds-btn-sm" @click="removeLine(idx)">✕</button>
                  </div>
                </div>
              </div>

              <div class="col-12 d-flex justify-content-between align-items-center pt-2 border-top">
                <label class="d-flex align-items-center gap-2 small mb-0">
                  <input type="checkbox" v-model="form.auto_issue" /> [[ labels.autoIssue ]]
                </label>
                <div class="fw-bold">Total ≈ [[ estimatedTotal.toFixed(2) ]] [[ form.currency_code ]]</div>
              </div>

              <div class="col-12 d-flex flex-column-reverse flex-sm-row justify-content-end gap-2 mt-2">
                <button type="button" class="ds-btn ds-btn-secondary" @click="modalOpen = false">[[ labels.cancel ]]</button>
                <button type="submit" class="ds-btn ds-btn-primary" :disabled="$store.state.saving">[[ labels.save ]]</button>
              </div>
            </form>
          </div>
        </div>
      </div>
    `,
    methods: {
      icon(name: string, fill?: string) {
        return iconUrl(name, fill);
      },
      statusBadge(st: string) {
        if (st === 'paid') return 'ds-badge-success';
        if (st === 'issued' || st === 'partially_paid') return 'ds-badge-warning';
        if (st === 'cancelled') return 'ds-badge-danger';
        return 'ds-badge-neutral';
      },
      statusLabel(st: string) {
        const map: Record<string, string> = {
          draft: this.labels.statusDraft || 'Brouillon',
          issued: this.labels.statusIssued || 'Émise',
          partially_paid: this.labels.statusPartiallyPaid || 'Partiel',
          paid: this.labels.statusPaid || 'Payée',
          cancelled: this.labels.statusCancelled || 'Annulée',
        };
        return map[st] || st;
      },
      setTab(tab: string) {
        this.$store.commit('SET_TAB', tab);
        this.$router.push('/' + tab);
        this.$store.dispatch('fetchAll');
      },
      onSearch(val: string) {
        this.$store.commit('SET_SEARCH', val);
        if (searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(() => this.$store.dispatch('fetchAll'), 250);
      },
      onSourceFilter(val: string) {
        this.$store.commit('SET_SOURCE_FILTER', val);
        if (searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(() => this.$store.dispatch('fetchAll'), 250);
      },
      onPageChange(page: number) {
        this.$store.commit('SET_PAGE', page);
        this.$store.dispatch('fetchAll');
      },
      onPerPageChange(perPage: number) {
        this.$store.commit('SET_PER_PAGE', perPage);
        this.$store.dispatch('fetchAll');
      },
      openCreate() {
        this.form = {
          invoice_type: 'customer_invoice',
          partner_name: '',
          partner_email: '',
          currency_code: 'XAF',
          auto_issue: false,
          lines: [{ description: '', quantity: 1, unit_price: 0, tax_rate: 0 }],
        };
        this.modalOpen = true;
      },
      addLine() {
        this.form.lines.push({ description: '', quantity: 1, unit_price: 0, tax_rate: 0 });
      },
      updateLine(idx: number, field: string, value: any) {
        if (!this.form.lines[idx]) return;
        this.form.lines[idx][field] = value;
      },
      removeLine(idx: number) {
        this.form.lines.splice(idx, 1);
      },
      async submitCreate() {
        const ok = await this.$store.dispatch('createInvoice', {
          payload: this.form,
          successMessage: this.labels.savedSuccess,
        });
        if (ok) this.modalOpen = false;
      },
      async onIssue(id: string) {
        await this.$store.dispatch('runLifecycleAction', {
          action: 'issue',
          payload: { invoice_id: id },
          successMessage: this.labels.issuedSuccess,
        });
      },
      async onPay(inv: any) {
        const raw = window.prompt(this.labels.payPrompt || 'Montant à encaisser :', String(inv.amount_due));
        if (!raw) return;
        await this.$store.dispatch('runLifecycleAction', {
          action: 'pay',
          payload: { invoice_id: inv.id, amount: raw },
          successMessage: this.labels.paidSuccess,
        });
      },
      async onDelete(id: string) {
        if (!window.confirm(this.labels.deleteConfirm || 'Confirmer ?')) return;
        await this.$store.dispatch('deleteInvoice', { id, successMessage: this.labels.deletedSuccess });
      },
    },
    mounted() {
      const hash = (window.location.hash || '').replace(/^#\/?/, '').split('?')[0];
      if (['all', 'draft', 'issued', 'paid', 'cancelled'].includes(hash)) {
        this.$store.commit('SET_TAB', hash);
      }
      this.$store.dispatch('fetchAll');
    },
  });

  app.use(store);
  app.use(router);
  app.mount('#melodi-invoicing-app');
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', mountInvoicingSpa);
} else {
  mountInvoicingSpa();
}
