import datetime
from collections import defaultdict
from dataclasses import dataclass
from math import inf
import boto3
import csv

from typing import Self, Dict

@dataclass(frozen=True, slots=True)
class CostData:
    service_name: str
    previous_month_total: float
    last_month_total: float
    
    SPEND_THRESHOLD: float = 0.01

    @property
    def percent_difference(self) -> float:
        match self.previous_month_total:
            case x if x > 0:
                return ((self.last_month_total - x) / x) * 100
            case _:
                return inf

    @property
    def cost_difference(self) -> float:
        return self.last_month_total - self.previous_month_total

    def has_spend(self) -> bool:
        return all(cost > self.SPEND_THRESHOLD for cost in 
                  (self.previous_month_total, self.last_month_total))
                  
    @classmethod
    def from_cost_dict(cls, service: str, costs: dict[str, float]) -> Self:
        return cls(
            service_name=service,
            previous_month_total=costs.get(service, 0.0),
            last_month_total=costs.get(service, 0.0)
        )

# Initialize the AWS Cost Explorer client
client = boto3.client("ce", region_name="us-east-1")  # Change the region if needed


from datetime import date
from dateutil.relativedelta import relativedelta

def previous_month(count: int) -> tuple[date, date]:
    """Get the first day of a past month and the first day of the following month.
    
    Args:
        count: Number of months to look back
        
    Returns:
        Tuple of (start_date, end_date) for the month range
    """
    today = date.today()
    start_date = today.replace(day=1) - relativedelta(months=count)
    end_date = start_date + relativedelta(months=1)
    return start_date, end_date
    

def time_period_month_range(
    start_months_ago: int = 2,
    include_current: bool = False,
) -> Dict[str, str]:
    """Calculate time period for AWS Cost Explorer queries.
    
    Args:
        start_months_ago: Number of months to look back
        include_current: Whether to include current month
        
    Returns:
        Dict with Start and End dates in YYYY-MM-DD format
    """
    today = date.today()
    
    if include_current:
        end_date = today
    else:
        # End at last day of previous month
        end_date = today.replace(day=1) - relativedelta(days=1)
    
    # Start at first day of month N months ago
    start_date = (end_date - relativedelta(months=start_months_ago-1)).replace(day=1)
    
    return {
        "Start": start_date.strftime("%Y-%m-%d"),
        "End": end_date.strftime("%Y-%m-%d")
    }

# Function to get the month name
def get_month_name(date) -> str:
    return date.strftime("%B %Y")

# Retrieve AWS cost and usage data for the previous and current months
# results = []
# for start, end in [
#     (start_of_previous_month, end_of_previous_month),
#     (start_of_last_month, end_of_last_month),
# ]:
#     response = client.get_cost_and_usage(
#         TimePeriod={
#             "Start": start.strftime("%Y-%m-%d"),
#             "End": end.strftime("%Y-%m-%d"),
#         },
#         Granularity="MONTHLY",
#         Metrics=["UnblendedCost"],
#         GroupBy=[
#             # {"Type": "DIMENSION", "Key": "SERVICE"},
#             {"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"},
#         ],
#     )
#     service_costs = defaultdict(float)
#
#     for result in response["ResultsByTime"]:
#         for group in result["Groups"]:
#             service = group["Keys"][0]
#             cost = float(group["Metrics"]["UnblendedCost"]["Amount"])
#             service_costs[service] += cost
#
#     results.append(service_costs)
#
# # Create CostData objects and filter out services with zero costs for both months
# cost_data_objects = []
# for service, cost_current in results[1].items():
#     cost_previous = results[0].get(service, 0)
#     cost_data = CostData(service, cost_previous, cost_current)
#     if cost_data.has_spend():
#         cost_data_objects.append(cost_data)
#
# # Sort services by the highest cost for the current month
# cost_data_objects.sort(key=lambda obj: obj.cost_difference, reverse=True)
#
# # Write the results to a CSV file
# csv_filename = "cost_data.csv"
# totals = [0.0, 0.0]
# with open(csv_filename, mode='w', newline='') as csv_file:
#     csv_writer = csv.writer(csv_file)
#     csv_writer.writerow(["Service", get_month_name(start_of_previous_month), get_month_name(start_of_last_month), "Percent Difference"])
#     for cost_data in cost_data_objects:
#         totals[0] += cost_data.previous_month_total
#         totals[1] += cost_data.last_month_total
#         csv_writer.writerow([cost_data.service_name, cost_data.previous_month_total, cost_data.last_month_total, cost_data.percent_difference])
#     csv_writer.writerow(["*Total*", totals[0], totals[1], ((totals[1] - totals[0]) / totals[0]) * 100])
#
# print(f"CSV data written to {csv_filename}")
