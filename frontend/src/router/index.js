import { createRouter, createWebHistory } from 'vue-router'
import SilverfishView from '../views/SilverfishView.vue'

const routes = [
  {
    path: '/',
    name: 'Silverfish',
    component: SilverfishView
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
