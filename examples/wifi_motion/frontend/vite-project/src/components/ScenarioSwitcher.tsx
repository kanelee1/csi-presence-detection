import { useState } from 'react'

import { getScenario, IS_MOCK, setScenario } from '../api/client'
import { SCENARIOS, type ScenarioName } from '../api/fixtures'

import styles from './ScenarioSwitcher.module.css'

const NAMES = Object.keys(SCENARIOS) as ScenarioName[]

/**
 * Dev-only control for stepping through the fixtures.
 *
 * Renders nothing unless VITE_MOCK=1, so it cannot reach the demo build. Clicking sets a
 * module variable in api/client; the next poll picks it up half a second later.
 */
export function ScenarioSwitcher() {
  const [active, setActive] = useState<ScenarioName>(getScenario())

  if (!IS_MOCK) return null

  return (
    <div className={styles.switcher}>
      <span className={styles.label}>MOCK</span>
      {NAMES.map((name) => (
        <button
          key={name}
          type="button"
          className={name === active ? styles.on : styles.off}
          onClick={() => {
            setScenario(name)
            setActive(name)
          }}
        >
          {name}
        </button>
      ))}
    </div>
  )
}
