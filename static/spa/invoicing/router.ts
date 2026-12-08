// @ts-nocheck
import { MelodiRouter } from '/static/base/melodiJS/index.js';

const EmptyView = { template: '<div></div>' };

export const router = new MelodiRouter({
  mode: 'hash',
  routes: [
    { path: '/', name: 'inv-root', component: EmptyView },
    { path: '/all', name: 'inv-all', component: EmptyView },
    { path: '/draft', name: 'inv-draft', component: EmptyView },
    { path: '/issued', name: 'inv-issued', component: EmptyView },
    { path: '/paid', name: 'inv-paid', component: EmptyView },
    { path: '/cancelled', name: 'inv-cancelled', component: EmptyView },
    { path: '*', name: 'inv-fallback', component: EmptyView },
  ],
});
