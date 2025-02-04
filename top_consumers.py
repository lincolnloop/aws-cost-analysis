from datetime import datetime, timedelta
from collections.abc import Sequence
from typing import NamedTuple
import boto3

class IOUsage(NamedTuple):
    instance_id: str
    iops: float

def get_io_usage(
    client: boto3.client,
    instance_id: str,
    *,
    start_time: datetime,
    end_time: datetime,
) -> float:
    response = client.get_metric_statistics(
        Namespace="AWS/RDS",
        MetricName="Aurora:StorageIOUsage",
        Dimensions=[{"Name": "DBInstanceIdentifier", "Value": instance_id}],
        StartTime=start_time,
        EndTime=end_time,
        Period=3600,
        Statistics=["Average"],
    )
    
    if datapoints := response.get("Datapoints"):
        return sum(d["Average"] for d in datapoints) / len(datapoints)
    return 0.0

def analyze_io_usage(
    db_instances: Sequence[str],
    *,
    region: str = "us-west-2",
    days: int = 1,
) -> list[IOUsage]:
    client = boto3.client("cloudwatch", region_name=region)
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(days=days)

    return sorted(
        (
            IOUsage(db, get_io_usage(client, db, start_time=start_time, end_time=end_time))
            for db in db_instances
        ),
        key=lambda x: x.iops,
        reverse=True,
    )

def main() -> None:
    # List of DB Instances - consider moving to config file
    db_instances = [
        "iris-prod-serverless",
        "iris-prod-serverless-02", 
        "iris-support-cluster",
        "apppack-database-caldgstats-aurorainstance-gtmefzdotyba",
        "apppack-database-iris-ext-sandbox-aurorainstance-g9ilft80t2hl",
        "aa5gek8hq7fppj",
    ]

    results = analyze_io_usage(db_instances)
    
    print("Top IO-Consuming Aurora Instances:")
    for result in results:
        print(f"{result.instance_id}: {result.iops:.2f} IOPS")

if __name__ == "__main__":
    main()