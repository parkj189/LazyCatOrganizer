import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { direct } from '../cat/show'
import { loadPictures } from '../cat/sprites'
import { connect } from '../state'
import '../theme.css'
import { Panel } from './Panel'

const root = createRoot(document.getElementById('root')!)
const pictures = await loadPictures() // so that the cat is there from the first moment on
connect(() => root.render(<StrictMode><Panel pictures={pictures} /></StrictMode>), direct)
