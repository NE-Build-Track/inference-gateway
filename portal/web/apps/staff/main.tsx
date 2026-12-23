import { createRoot } from 'react-dom/client'
import { StaffApp } from '../../src/staff/StaffApp.tsx'

const root = document.getElementById('root')
if (root) createRoot(root).render(<StaffApp />)
