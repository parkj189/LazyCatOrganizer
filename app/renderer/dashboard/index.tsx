import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { connect } from '../state'
import '../theme.css'
import { Dashboard } from './Dashboard'

const root = createRoot(document.getElementById('root')!)
connect(() => root.render(<StrictMode><Dashboard /></StrictMode>))
