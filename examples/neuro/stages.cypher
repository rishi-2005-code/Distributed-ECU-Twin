MERGE (:Stage {name:'Wet well'});
MERGE (:Stage {name:'Buffer'});
MERGE (:Stage {name:'Screen'});
MERGE (:Stage {name:'Outlet'});
MATCH (a:Stage {name:'Wet well'}),(b:Stage {name:'Buffer'}) MERGE (a)-[:FEEDS]->(b) MERGE (b)-[:CAN_BLOCK]->(a);
MATCH (a:Stage {name:'Buffer'}),(b:Stage {name:'Screen'}) MERGE (a)-[:FEEDS]->(b) MERGE (b)-[:CAN_BLOCK]->(a);
MATCH (a:Stage {name:'Screen'}),(b:Stage {name:'Outlet'}) MERGE (a)-[:FEEDS]->(b) MERGE (b)-[:CAN_BLOCK]->(a);
