import { NodeTable } from './components/NodeTable'
import { RoomMap } from './components/RoomMap'
import { ScenarioSwitcher } from './components/ScenarioSwitcher'
import { TopBar } from './components/TopBar'
import { useRoomStatus } from './hooks/useRoomStatus'

import styles from './App.module.css'

export default function App() {
  const { doc, error, updatedAt } = useRoomStatus()

  return (
    <div className={styles.app}>
      <TopBar doc={doc} error={error} />
      <RoomMap doc={doc} updatedAt={updatedAt} />
      <NodeTable links={doc?.links ?? []} />
      <ScenarioSwitcher />
    </div>
  )
}
