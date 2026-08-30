import { EventLog } from './components/EventLog'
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

      <div className={styles.row}>
        <RoomMap doc={doc} updatedAt={updatedAt} />
        <div className={styles.side}>
          <NodeTable links={doc?.links ?? []} />
          <EventLog />
        </div>
      </div>

      <ScenarioSwitcher />
    </div>
  )
}
