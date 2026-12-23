import { createRoot } from 'react-dom/client'
import { CustomerApp } from '../../src/customer/CustomerApp.tsx'

const root = document.getElementById('root')
if (root) createRoot(root).render(<CustomerApp />)
